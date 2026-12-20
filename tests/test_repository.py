"""
Repository Tests

Tests for UserRepository and RefreshTokenRepository on the test PostgreSQL, with a second
connection where row locks between two requests are the point.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from threading import Thread
from typing import Any, Final

from pytest import fixture, raises

from dummy_user_manager.core import (
    EmailAlreadyExistsError,
    UserNotFoundError,
)
from dummy_user_manager.db import Connection
from dummy_user_manager.repositories import RefreshTokenRepository, UserRepository

from .conftest import database_on, open_connection

NOW: datetime = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)
LATER: datetime = NOW + timedelta(days=1)

# How long a blocked statement is given to (wrongly) finish before the test checks it is still
# waiting for the other connection's lock.
LOCK_WAIT_SECONDS: Final[float] = 0.5


class Background:
    """
    Run a call on another thread and keep its result, to show that it waits for a lock.
    """

    def __init__(self, call: Callable[[], Any]) -> None:
        """
        Start the call.

        Args:
            call (Callable[[], Any]): What to run.
        """
        self.result: Any = None
        self.thread: Thread = Thread(target=self._run, args=(call,))
        self.thread.start()

    def _run(self, call: Callable[[], Any]) -> None:
        """
        Run the call and keep what it returns.

        Args:
            call (Callable[[], Any]): What to run.
        """
        self.result = call()

    def waiting(self) -> bool:
        """
        Tell whether the call is still running after LOCK_WAIT_SECONDS.

        Returns:
            bool: True when it has not finished.
        """
        self.thread.join(LOCK_WAIT_SECONDS)

        return self.thread.is_alive()

    def finish(self) -> Any:
        """
        Wait for the call to end.

        Returns:
            Any: What the call returned.
        """
        self.thread.join()

        return self.result


@fixture()
def owner(repository: UserRepository) -> str:
    """
    A user to own refresh tokens (the foreign key needs one).

    Args:
        repository (UserRepository): Repository fixture.

    Returns:
        str: The user's ID.
    """
    return repository.create("Owen Tokens", "owen@example.com", "hashed_pw")["id"]


@fixture()
def second_db(database_url: str) -> Iterator[Connection]:
    """
    A second connection to the test database, as another request would have.

    Args:
        database_url (str): The session's database URL.

    Yields:
        Connection: The connection.
    """
    connection: Connection = open_connection(database_url)

    yield connection

    connection.close()


class TestCreate:
    """
    Tests for UserRepository.create.
    """

    def test_creates_user(self, repository: UserRepository) -> None:
        """
        A valid user creation returns a dict with the expected fields,
        is_active True, and is_blocked False.

        Args:
            repository (UserRepository): Repository fixture.
        """
        user: dict[str, Any] = repository.create("Alice Silva", "alice@example.com", "hashed_pw")

        assert user["name"] == "Alice Silva"
        assert user["email"] == "alice@example.com"
        assert user["is_active"] is True
        assert user["is_blocked"] is False
        assert "id" in user

    def test_duplicate_email_raises(self, repository: UserRepository) -> None:
        """
        Creating two users with the same email raises EmailAlreadyExistsError.

        Args:
            repository (UserRepository): Repository fixture.
        """
        repository.create("Alice Silva", "alice@example.com", "hashed_pw")

        with raises(EmailAlreadyExistsError):
            repository.create("Alice Clone", "alice@example.com", "hashed_pw")

    def test_duplicate_email_in_another_case_raises(self, repository: UserRepository) -> None:
        """
        The unique index is on lower(email): the same address in other letters is a duplicate.

        Args:
            repository (UserRepository): Repository fixture.
        """
        repository.create("Alice Silva", "alice@example.com", "hashed_pw")

        with raises(EmailAlreadyExistsError):
            repository.create("Alice Clone", "Alice@Example.COM", "hashed_pw")

    def test_duplicate_inside_a_transaction_keeps_it_usable(
        self, repository: UserRepository
    ) -> None:
        """
        A duplicate email inside an open transaction rolls back only its savepoint, so the
        caller's transaction goes on.

        Args:
            repository (UserRepository): Repository fixture.
        """
        repository.create("Alice Silva", "alice@example.com", "hashed_pw")

        with repository.transaction():
            with raises(EmailAlreadyExistsError):
                repository.create("Alice Clone", "alice@example.com", "hashed_pw")

            repository.create("Bruno Lima", "bruno@example.com", "hashed_pw")

        assert repository.get_by_email("bruno@example.com")["name"] == "Bruno Lima"

    def test_timestamps_are_utc(self, repository: UserRepository) -> None:
        """
        created_at and updated_at come back aware, in UTC.

        Args:
            repository (UserRepository): Repository fixture.
        """
        user: dict[str, Any] = repository.create("Alice Silva", "alice@example.com", "pw")

        assert user["created_at"].utcoffset() == timedelta(0)
        assert user["updated_at"].utcoffset() == timedelta(0)


class TestGetById:
    """
    Tests for UserRepository.get_by_id.
    """

    def test_returns_user(self, repository: UserRepository) -> None:
        """
        A user can be retrieved by the ID returned at creation.

        Args:
            repository (UserRepository): Repository fixture.
        """
        created: dict[str, Any] = repository.create("Alice Silva", "alice@example.com", "hashed_pw")
        found: dict[str, Any] = repository.get_by_id(created["id"])

        assert found["id"] == created["id"]

    def test_id_in_another_spelling(self, repository: UserRepository) -> None:
        """
        Spellings of a UUID that Python accepts and PostgreSQL does not find the user, instead
        of reaching the database as they are and failing there.

        Args:
            repository (UserRepository): Repository fixture backed by the test database.
        """
        user_id: str = repository.create("Alice Silva", "alice@example.com", "hash")["id"]
        digits: str = user_id.replace("-", "")

        for spelling in (f"urn:uuid:{user_id}", f"{{{user_id}}}", f"{digits[:3]}-{digits[3:]}"):
            assert repository.get_by_id(spelling)["id"] == user_id
            assert repository.update(spelling, {"name": "Alice Lima"})["id"] == user_id

        repository.delete(f"urn:uuid:{user_id}")

        with raises(UserNotFoundError):
            repository.get_by_id(user_id)

    def test_not_found_raises(self, repository: UserRepository) -> None:
        """
        Fetching a non-existent ID raises UserNotFoundError.

        Args:
            repository (UserRepository): Repository fixture.
        """
        with raises(UserNotFoundError):
            repository.get_by_id("nonexistent-id")


class TestGetAll:
    """
    Tests for UserRepository.get_all.
    """

    def test_returns_all_users(self, repository: UserRepository) -> None:
        """
        All inserted users are returned when no filters are applied.

        Args:
            repository (UserRepository): Repository fixture.
        """
        repository.create("Alice Silva", "alice@example.com", "pw")
        repository.create("Bob Ferreira", "bob@example.com", "pw")

        users: list[dict[str, Any]]
        total: int
        users, total = repository.get_all()

        assert total == 2
        assert len(users) == 2

    def test_filter_by_name(self, repository: UserRepository) -> None:
        """
        Filtering by name returns only users whose name contains the given substring.

        Args:
            repository (UserRepository): Repository fixture.
        """
        repository.create("Alice Silva", "alice@example.com", "pw")
        repository.create("Bob Ferreira", "bob@example.com", "pw")

        users: list[dict[str, Any]]
        total: int

        users, total = repository.get_all(name="alice")

        assert total == 1
        assert users[0]["name"] == "Alice Silva"

    def test_filters_match_the_text_itself(self, repository: UserRepository) -> None:
        """
        `%`, `_` and `\\` in a filter match themselves instead of acting as ILIKE wildcards, and
        a NUL character, which PostgreSQL refuses, matches nobody.

        Args:
            repository (UserRepository): Repository fixture backed by the test database.
        """
        repository.create("Alice Silva", "alice_silva@example.com", "hash")
        repository.create("Alice Souza", "alicexsilva@example.com", "hash")

        users: list[dict[str, Any]]
        total: int
        users, total = repository.get_all(email="alice_silva")

        assert total == 1
        assert [found["email"] for found in users] == ["alice_silva@example.com"]

        for text in ("%", "_", "\\", "\x00"):
            assert repository.get_all(name=text) == ([], 0)

        assert repository.get_all(email="\x00") == ([], 0)

    def test_filter_by_is_active(self, repository: UserRepository) -> None:
        """
        Filtering by is_active correctly separates active from inactive users.

        Args:
            repository (UserRepository): Repository fixture.
        """
        created: dict[str, Any] = repository.create("Alice Silva", "alice@example.com", "pw")
        repository.inactivate(created["id"])

        users: list[dict[str, Any]]
        total: int

        users, total = repository.get_all(is_active=False)

        assert total == 1

        users, total = repository.get_all(is_active=True)

        assert total == 0

    def test_pagination(self, repository: UserRepository) -> None:
        """
        Pagination limits the returned records while total reflects the full count.

        Args:
            repository (UserRepository): Repository fixture.
        """
        for i in range(5):
            repository.create(f"User{i} Silva", f"user{i}@example.com", "pw")

        users: list[dict[str, Any]]
        total: int

        users, total = repository.get_all(limit=2, offset=0)

        assert total == 5
        assert len(users) == 2


class TestUpdate:
    """
    Tests for UserRepository.update.
    """

    def test_updates_name(self, repository: UserRepository) -> None:
        """
        Updating the name field persists the new value.

        Args:
            repository (UserRepository): Repository fixture.
        """
        created: dict[str, Any] = repository.create("Alice Silva", "alice@example.com", "pw")
        updated: dict[str, Any] = repository.update(created["id"], {"name": "Alice Santos"})

        assert updated["name"] == "Alice Santos"

    def test_duplicate_email_on_update_raises(self, repository: UserRepository) -> None:
        """
        Updating a user's email to one already in use raises EmailAlreadyExistsError.

        Args:
            repository (UserRepository): Repository fixture.
        """
        alice: dict[str, Any] = repository.create("Alice Silva", "alice@example.com", "pw")

        repository.create("Bob Ferreira", "bob@example.com", "pw")

        with raises(EmailAlreadyExistsError):
            repository.update(alice["id"], {"email": "bob@example.com"})

    def test_update_nonexistent_raises(self, repository: UserRepository) -> None:
        """
        Updating a non-existent user raises UserNotFoundError.

        Args:
            repository (UserRepository): Repository fixture.
        """
        with raises(UserNotFoundError):
            repository.update("nonexistent-id", {"name": "Ghost"})


class TestInactivate:
    """
    Tests for UserRepository.inactivate.
    """

    def test_sets_is_active_false(self, repository: UserRepository) -> None:
        """
        Inactivating a user sets is_active to False without deleting the record.

        Args:
            repository (UserRepository): Repository fixture.
        """
        created: dict[str, Any] = repository.create("Alice Silva", "alice@example.com", "pw")
        updated: dict[str, Any] = repository.inactivate(created["id"])

        assert updated["is_active"] is False

    def test_inactivate_nonexistent_raises(self, repository: UserRepository) -> None:
        """
        Inactivating a non-existent user raises UserNotFoundError.

        Args:
            repository (UserRepository): Repository fixture.
        """
        with raises(UserNotFoundError):
            repository.inactivate("nonexistent-id")


class TestReactivate:
    """
    Tests for UserRepository.reactivate.
    """

    def test_sets_is_active_true(self, repository: UserRepository) -> None:
        """
        Reactivating a user sets is_active to True, is_blocked to False,
        and resets failed_login_attempts.

        Args:
            repository (UserRepository): Repository fixture.
        """
        created: dict[str, Any] = repository.create("Alice Silva", "alice@example.com", "pw")

        repository.inactivate(created["id"])

        updated: dict[str, Any] = repository.reactivate(created["id"])

        assert updated["is_active"] is True

    def test_reactivate_nonexistent_raises(self, repository: UserRepository) -> None:
        """
        Reactivating a non-existent user raises UserNotFoundError.

        Args:
            repository (UserRepository): Repository fixture.
        """
        with raises(UserNotFoundError):
            repository.reactivate("nonexistent-id")


class TestUnblock:
    """
    Tests for UserRepository.unblock.
    """

    def test_unblocks_user(self, repository: UserRepository) -> None:
        """
        Unblocking a user sets is_active to True, is_blocked to False,
        and resets failed_login_attempts.

        Args:
            repository (UserRepository): Repository fixture.
        """
        created: dict[str, Any] = repository.create("Alice Silva", "alice@example.com", "pw")

        repository.block(created["id"])

        updated: dict[str, Any] = repository.unblock(created["id"])

        assert updated["is_active"] is True
        assert updated["is_blocked"] is False
        assert updated["failed_login_attempts"] == 0

    def test_unblock_nonexistent_raises(self, repository: UserRepository) -> None:
        """
        Unblocking a non-existent user raises UserNotFoundError.

        Args:
            repository (UserRepository): Repository fixture.
        """
        with raises(UserNotFoundError):
            repository.unblock("nonexistent-id")


class TestIncrementFailedAttempts:
    """
    Tests for UserRepository.increment_failed_attempts.
    """

    def test_increments_counter(self, repository: UserRepository) -> None:
        """
        Each call increments failed_login_attempts by 1.

        Args:
            repository (UserRepository): Repository fixture.
        """
        created: dict[str, Any] = repository.create("Alice Silva", "alice@example.com", "pw")
        count: int = repository.increment_failed_attempts(created["id"])

        assert count == 1

        count = repository.increment_failed_attempts(created["id"])

        assert count == 2


class TestDelete:
    """
    Tests for UserRepository.delete.
    """

    def test_deletes_user(self, repository: UserRepository) -> None:
        """
        Deleting a user removes the record so it can no longer be retrieved.

        Args:
            repository (UserRepository): Repository fixture.
        """
        created: dict[str, Any] = repository.create("Alice Silva", "alice@example.com", "pw")

        repository.delete(created["id"])

        with raises(UserNotFoundError):
            repository.get_by_id(created["id"])

    def test_delete_cascades_to_refresh_tokens(
        self, repository: UserRepository, token_repository: RefreshTokenRepository, owner: str
    ) -> None:
        """
        The foreign key deletes a user's refresh tokens with the user.

        Args:
            repository (UserRepository): Repository fixture.
            token_repository (RefreshTokenRepository): Token repository fixture.
            owner (str): The ID of the tokens' owner.
        """
        token_repository.create("hash", owner, LATER)

        repository.delete(owner)

        assert token_repository.get("hash") is None

    def test_delete_nonexistent_raises(self, repository: UserRepository) -> None:
        """
        Deleting a non-existent user raises UserNotFoundError.

        Args:
            repository (UserRepository): Repository fixture.
        """
        with raises(UserNotFoundError):
            repository.delete("nonexistent-id")


class TestRefreshTokenConsume:
    """
    Tests for RefreshTokenRepository.consume, the conditional revoke behind token rotation.
    """

    def test_consumes_only_once(self, token_repository: RefreshTokenRepository, owner: str) -> None:
        """
        The first consume revokes the token and returns its user; the second returns nothing.

        Args:
            token_repository (RefreshTokenRepository): Token repository fixture.
            owner (str): The ID of the token's owner.
        """
        token_repository.create("hash", owner, LATER)

        assert token_repository.consume("hash", NOW) == owner
        assert token_repository.consume("hash", NOW) is None

        stored: dict[str, Any] | None = token_repository.get("hash")

        assert stored is not None
        assert stored["revoked_at"] == NOW

    def test_expired_token_is_not_consumed(
        self, token_repository: RefreshTokenRepository, owner: str
    ) -> None:
        """
        An expired token is neither returned nor marked as revoked.

        Args:
            token_repository (RefreshTokenRepository): Token repository fixture.
            owner (str): The ID of the token's owner.
        """
        token_repository.create("hash", owner, NOW)

        assert token_repository.consume("hash", NOW) is None

        stored: dict[str, Any] | None = token_repository.get("hash")

        assert stored is not None
        assert stored["revoked_at"] is None

    def test_unknown_token_is_not_consumed(self, token_repository: RefreshTokenRepository) -> None:
        """
        A hash that was never stored returns nothing.

        Args:
            token_repository (RefreshTokenRepository): Token repository fixture.
        """
        assert token_repository.consume("never-stored", NOW) is None

    def test_second_consume_waits_for_the_rotation(
        self, token_repository: RefreshTokenRepository, second_db: Connection, owner: str
    ) -> None:
        """
        While one connection's rotation is open (token consumed, successor not yet stored), a
        second consume of the same token waits; once the rotation commits, it gets nothing.

        Args:
            token_repository (RefreshTokenRepository): Token repository fixture.
            second_db (Connection): Another request's connection.
            owner (str): The ID of the token's owner.
        """
        other: RefreshTokenRepository = RefreshTokenRepository(database_on(second_db))

        token_repository.create("hash", owner, LATER)

        with token_repository.transaction():
            assert token_repository.consume("hash", NOW) == owner

            second: Background = Background(lambda: other.consume("hash", NOW))

            assert second.waiting()

            token_repository.create("next", owner, LATER)

        assert second.finish() is None

    def test_delete_all_waits_and_deletes_the_successor(
        self, token_repository: RefreshTokenRepository, second_db: Connection, owner: str
    ) -> None:
        """
        A delete-all that starts during a rotation runs after it, so the token the rotation
        stores is deleted too: a reused token never leaves a live successor.

        Args:
            token_repository (RefreshTokenRepository): Token repository fixture.
            second_db (Connection): Another request's connection.
            owner (str): The ID of the tokens' owner.
        """
        other: RefreshTokenRepository = RefreshTokenRepository(database_on(second_db))

        token_repository.create("hash", owner, LATER)

        with token_repository.transaction():
            token_repository.consume("hash", NOW)

            delete_all: Background = Background(lambda: other.delete_all_for_user(owner))

            assert delete_all.waiting()

            token_repository.create("next", owner, LATER)

        delete_all.finish()

        assert token_repository.get("next") is None

    def test_get_locked_reads_again_after_the_wait(
        self, token_repository: RefreshTokenRepository, second_db: Connection, owner: str
    ) -> None:
        """
        Whoever decides on a token waits for the change of its owner in progress, then sees the
        token as that change left it: here, gone. With what it read before the wait, a token from
        before a new password would still pass for a reuse.

        Args:
            token_repository (RefreshTokenRepository): Token repository fixture.
            second_db (Connection): Another request's connection.
            owner (str): The ID of the token's owner.
        """
        other: RefreshTokenRepository = RefreshTokenRepository(database_on(second_db))

        token_repository.create("hash", owner, LATER)

        with token_repository.transaction():
            token_repository.delete_all_for_user(owner)

            reading: Background = Background(lambda: other.run(lambda: other.get_locked("hash")))

            assert reading.waiting()

        assert reading.finish() is None


class TestRefreshTokenDelete:
    """
    Tests for RefreshTokenRepository.delete_unused and delete_all_for_user.
    """

    def test_deletes_only_a_token_that_was_not_exchanged(
        self, token_repository: RefreshTokenRepository, owner: str
    ) -> None:
        """
        A live token goes. One that a refresh exchanged stays, and so do the others.

        Args:
            token_repository (RefreshTokenRepository): Token repository fixture.
            owner (str): The ID of the tokens' owner.
        """
        for token_hash in ("live", "exchanged", "another"):
            token_repository.create(token_hash, owner, LATER)

        token_repository.consume("exchanged", NOW)

        for token_hash in ("live", "exchanged", "never-stored"):
            token_repository.delete_unused(token_hash)

        exchanged: dict[str, Any] | None = token_repository.get("exchanged")

        assert token_repository.get("live") is None
        assert token_repository.get("another") is not None
        assert exchanged is not None and exchanged["revoked_at"] == NOW

    def test_deletes_all_of_that_user_only(
        self, repository: UserRepository, token_repository: RefreshTokenRepository, owner: str
    ) -> None:
        """
        Every token of the user goes, the exchanged ones included; another user's tokens stay.

        Args:
            repository (UserRepository): Repository fixture.
            token_repository (RefreshTokenRepository): Token repository fixture.
            owner (str): The ID of the tokens' owner.
        """
        someone_else: str = repository.create("Sara Lopes", "sara@example.com", "pw")["id"]

        token_repository.create("live", owner, LATER)
        token_repository.create("exchanged", owner, LATER)
        token_repository.consume("exchanged", NOW)
        token_repository.create("theirs", someone_else, LATER)

        token_repository.delete_all_for_user(owner)

        assert token_repository.get("live") is None
        assert token_repository.get("exchanged") is None
        assert token_repository.get("theirs") is not None

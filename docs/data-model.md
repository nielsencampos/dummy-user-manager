# Data Model

**English** · [Português (Brasil)](data-model.pt-BR.md) · [Español (Latinoamérica)](data-model.es-419.md)

What each table and each column of the database is for, its types and its rules. A test compares this page with the real database, so it cannot get old in silence.

Four tables: the users, the two kinds of token and the invites. The migrations in
`src/dummy_user_manager/db/migrations/` create them, and the API never creates nor changes a table.
PostgreSQL and MySQL have the same tables and columns, each in its own types.

Each description below starts with the comment that the table or the column has in the database, so a client
or a data catalog shows it too: `\d+ users` in psql, `SHOW FULL COLUMNS FROM users` in MySQL. The comment of
a table has `dummy-user-manager:` before it, which is how the MySQL migrations know their own tables.

- **Can be empty** says whether the column takes `NULL`, and what `NULL` means there.
- **Default** is what the database puts in when nothing is sent, as PostgreSQL writes it. For the current time
  MySQL has `CURRENT_TIMESTAMP(6)`.
- **IDs** are random UUIDs, made by the API. MySQL keeps them as 16 bytes: `BIN_TO_UUID(id)` makes them readable.
- **Times** are in UTC. PostgreSQL knows that, and shows them in the time zone of your session. MySQL's have no
  time zone: read them as UTC.

## `users`

One row per user of the API, including those who cannot log in now. An admin creates them, and so do `create-admin`,
the `ADMIN_*` variables and `seed`. Only an admin deletes one, for good, and their tokens and invite go along.
Inactivating keeps the row.

| Column | PostgreSQL | MySQL | Can be empty | Default | What it is |
|---|---|---|---|---|---|
| `id` | `UUID` | `BINARY(16)` | No | `gen_random_uuid()`, on PostgreSQL only | Random UUID of the user, to which the other tables point. Primary key; it never changes. |
| `name` | `TEXT` | `VARCHAR(255)` | No | - | Full name: at least first and last. Letters and spaces, accents included. It may repeat. |
| `email` | `TEXT` | `VARCHAR(320)` | No | - | What the user logs in with, in lowercase; no two users have the same. The index on `lower(email)` makes sure, even if something else writes to the table. |
| `password` | `TEXT` | `VARCHAR(255)` | No | - | bcrypt hash, never the password itself. A pending user has one too, of a random secret that is thrown away. |
| `role` | `TEXT` | `VARCHAR(16)` | No | `'user'` | An admin manages every user; a user, only their own account. `admin` or `user`, and the database refuses anything else. |
| `is_active` | `BOOLEAN` | `TINYINT(1)` | No | `true` | False when an admin turned the account off. Until an admin reactivates them, the user cannot log in nor use a token. Their refresh tokens are cancelled for good. |
| `is_blocked` | `BOOLEAN` | `TINYINT(1)` | No | `false` | True after too many wrong passwords in a row, until an admin unblocks the user. Meanwhile, the user cannot log in nor use a token. It never happens to the last admin who can log in. |
| `failed_login_attempts` | `INTEGER` | `INT` | No | `0` | Wrong passwords in a row; back to 0 at a login or when an admin unblocks the user. Reactivating does it too, and so does changing one's own password, where a wrong current password counts as well. At `MAX_LOGIN_ATTEMPTS` the user is blocked. Never negative. It does not count while the user is blocked, inactive or pending. |
| `created_at` | `TIMESTAMPTZ` | `DATETIME(6)` | No | `now()` | When the user was created; stored in UTC. |
| `updated_at` | `TIMESTAMPTZ` | `DATETIME(6)` | No | `now()` | Last change to the user. A login counts; a wrong password, only when it blocks the user. Stored in UTC. The API sets it, not a trigger: a change made by hand has to set it too. |
| `is_pending` | `BOOLEAN` | `TINYINT(1)` | No | `false` | True until the user has a password, set with an invite or by an admin. See [Users without a password](api-reference.md#users-without-a-password). |

## `refresh_tokens`

One row per refresh token, which renews a login without the password and works once. A login creates one, and so
does each renewal. The next login of the same user deletes their expired ones. Access tokens are not here nor in
any other table: the API checks their signature.

| Column | PostgreSQL | MySQL | Can be empty | Default | What it is |
|---|---|---|---|---|---|
| `token_hash` | `TEXT` | `VARCHAR(64)` | No | - | SHA-256 of the token. The token itself is never stored. Primary key: a token is always looked up by its hash. |
| `user_id` | `UUID` | `BINARY(16)` | No | - | Who logged in; deleting the user deletes the token. |
| `expires_at` | `TIMESTAMPTZ` | `DATETIME(6)` | No | - | The token stops working at this moment; stored in UTC. `REFRESH_TOKEN_EXPIRE_DAYS` after it was created. |
| `revoked_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Yes: not used nor cancelled | - | When the token was used or cancelled, empty if neither happened; stored in UTC. Only a renewal fills it now. A logout, a new password, an inactivation and a renewal by a blocked or inactive user delete the row; using a renewed token again, in a renewal or a logout, deletes every row of its user; a row that an older version cancelled stays until it expires. |
| `created_at` | `TIMESTAMPTZ` | `DATETIME(6)` | No | `now()` | When the token was created; stored in UTC. |

## `personal_access_tokens`

One row per personal token, with which a program calls the API as its owner. The owner creates it. When they create
another one, their expired and revoked ones are deleted. Nobody has more than 20 that work.

| Column | PostgreSQL | MySQL | Can be empty | Default | What it is |
|---|---|---|---|---|---|
| `id` | `UUID` | `BINARY(16)` | No | `gen_random_uuid()`, on PostgreSQL only | Random UUID that names the token in lists and logs; it gives no access. Primary key. |
| `user_id` | `UUID` | `BINARY(16)` | No | - | The owner, as whom the token acts; deleting the user deletes the token. |
| `name` | `TEXT` | `VARCHAR(100)` | No | - | Label chosen by the owner; it may repeat. 1 to 100 characters. |
| `token_hash` | `TEXT` | `VARCHAR(64)` | No | - | SHA-256 of the token. The token itself is never stored. No two are the same. |
| `scope` | `TEXT` | `VARCHAR(16)` | No | - | What the token may do: read only looks, read:write also changes. `read` or `read:write`, and the database refuses anything else. The API fills in `read` when none is sent. |
| `expires_at` | `TIMESTAMPTZ` | `DATETIME(6)` | No | - | The token stops working at this moment; stored in UTC. 1 to 365 days after it was created, 90 when the owner does not say. |
| `last_used_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Yes: never used | - | Last use, up to 5 minutes behind, empty if never used; stored in UTC. Writing it on every request would make every read write too. |
| `revoked_at` | `TIMESTAMPTZ` | `DATETIME(6)` | Yes: not cancelled | - | When the owner cancelled the token, empty if they did not; stored in UTC. A new password does not cancel it. |
| `created_at` | `TIMESTAMPTZ` | `DATETIME(6)` | No | `now()` | When the token was created; stored in UTC. |

## `user_invites`

At most one invite per user without a password, to set the first one. An admin asks for it. The row goes away when the
invite is used, when another one replaces it, when an admin sets the password, and when the user is inactivated or
deleted. An expired one stays until one of these happens.

| Column | PostgreSQL | MySQL | Can be empty | Default | What it is |
|---|---|---|---|---|---|
| `user_id` | `UUID` | `BINARY(16)` | No | - | Who the invite is for; deleting the user deletes the invite. Primary key, so nobody has two. |
| `invite_hash` | `TEXT` | `VARCHAR(64)` | No | - | SHA-256 of the invite. The invite itself is never stored. No two are the same. |
| `expires_at` | `TIMESTAMPTZ` | `DATETIME(6)` | No | - | The invite stops working at this moment; stored in UTC. 24 hours after it was created. |
| `created_at` | `TIMESTAMPTZ` | `DATETIME(6)` | No | `now()` | When the invite was created; stored in UTC. |

## Indexes and foreign keys

MySQL calls every primary key `PRIMARY`; the rest have the same name in both.

| Index | On | Why |
|---|---|---|
| `users_pkey` | `users (id)` | Primary key. |
| `users_email_key` | `users (lower(email))`, unique | Finds the user at a login, and refuses a second one with the same email, in capitals or not, even when two requests arrive together. |
| `users_role_idx` | `users (role)`, on MySQL only | Finds the admins. To check who is the last admin, the API locks the admins, and MySQL locks every row it goes through: without this index, every user. |
| `refresh_tokens_pkey` | `refresh_tokens (token_hash)` | Primary key. |
| `refresh_tokens_user_id_idx` | `refresh_tokens (user_id)` | Finds the tokens of a user, to cancel or delete them. |
| `personal_access_tokens_pkey` | `personal_access_tokens (id)` | Primary key. |
| `personal_access_tokens_token_hash_key` | `personal_access_tokens (token_hash)`, unique | Finds the token of each request. |
| `personal_access_tokens_user_id_idx` | `personal_access_tokens (user_id)` | Finds the tokens of a user, to list, count or delete them. |
| `user_invites_pkey` | `user_invites (user_id)` | Primary key. |
| `user_invites_invite_hash_key` | `user_invites (invite_hash)`, unique | Finds the invite that somebody is accepting. |

| Foreign key | From | To | Why |
|---|---|---|---|
| `refresh_tokens_user_id_fkey` | `refresh_tokens (user_id)` | `users (id)` | No session is left for a user who is gone. |
| `personal_access_tokens_user_id_fkey` | `personal_access_tokens (user_id)` | `users (id)` | No program goes on acting as a user who is gone. |
| `user_invites_user_id_fkey` | `user_invites (user_id)` | `users (id)` | No invite is left for a user who is gone. |

All three are `ON DELETE CASCADE`: deleting a user deletes these rows in the same statement.

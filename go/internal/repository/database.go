// Package repository is the only one that knows SQL. Each repository has the queries of one table, the
// same for PostgreSQL and MySQL. What the two do differently is behind the engine interface.
package repository

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"log/slog"
	"time"
	"uuid"

	"github.com/go-sql-driver/mysql"

	"dummy-user-manager/internal/config"
)

const (
	maxAttempts   = 3
	retryInterval = time.Second
)

// Database lends connections to the repositories, one unit of work at a time.
//
// The one from Open borrows a connection from the pool for each statement, which commits by itself. The
// one that Run gives to its function is the same thing inside a transaction: every repository made from
// it takes part in that transaction.
type Database struct {
	engine engine
	log    *slog.Logger
	pool   *sql.DB
	tx     *sql.Tx // nil outside a transaction
	depth  int     // how many savepoints are open inside tx
}

// executor is what *sql.Conn and *sql.Tx have in common.
type executor interface {
	ExecContext(ctx context.Context, query string, args ...any) (sql.Result, error)
	QueryContext(ctx context.Context, query string, args ...any) (*sql.Rows, error)
}

// Open opens the pool and waits up to 30 seconds for the first connection. It never creates the schema:
// see CheckSchema.
func Open(ctx context.Context, address config.Database, log *slog.Logger) (*Database, error) {
	var chosen engine = postgreSQL{address.PostgreSQL}

	if address.MySQL != nil {
		chosen = mySQL{address.MySQL}
	}

	if address.PostgreSQL != nil && address.PostgreSQL.RuntimeParams[optionsParameter] != "" {
		log.Warn("The `options` of DATABASE_URL, or PGOPTIONS, are ignored: the API sets its own")
	}

	connector, err := chosen.connector()
	if err != nil {
		return nil, err
	}

	database := &Database{engine: chosen, log: log, pool: sql.OpenDB(connector)}
	database.pool.SetMaxOpenConns(maxConnections)
	database.pool.SetMaxIdleConns(maxConnections)

	if err := database.waitForFirstConnection(ctx); err != nil {
		return nil, errors.Join(err, database.Close())
	}

	log.Info("Database pool open", "engine", chosen.name(), "max_size", maxConnections)

	return database, nil
}

func (d *Database) waitForFirstConnection(ctx context.Context) error {
	ctx, cancel := context.WithTimeout(ctx, poolTimeout)
	defer cancel()

	var problem error

	for {
		err := d.Ping(ctx)

		switch {
		case err == nil:
			return nil
		case errors.Is(err, mysql.ErrNoTLS):
			return &config.Error{
				Message: "The MySQL server does not offer TLS, which the API needs: enable it on the server.",
			}
		// The attempt that the deadline cut says only "timeout". The one before it says why.
		case problem == nil || ctx.Err() == nil:
			problem = err
		}

		select {
		case <-ctx.Done():
			return fmt.Errorf("no connection in %s: %w", poolTimeout, problem)
		case <-time.After(retryInterval):
		}
	}
}

// Close closes the pool. A transaction still open is undone by the server.
func (d *Database) Close() error { return d.pool.Close() }

// Ping runs a trivial query, to find out whether the database answers.
func (d *Database) Ping(ctx context.Context) error {
	var answer int

	return d.QueryRow(ctx, []any{&answer}, "SELECT 1")
}

// Users gives the queries of the users table.
func (d *Database) Users() UserRepository { return UserRepository{d} }

// RefreshTokens gives the queries of the refresh_tokens table.
func (d *Database) RefreshTokens() RefreshTokenRepository { return RefreshTokenRepository{d} }

// PersonalTokens gives the queries of the personal_access_tokens table.
func (d *Database) PersonalTokens() PersonalTokenRepository { return PersonalTokenRepository{d} }

// Invites gives the queries of the user_invites table.
func (d *Database) Invites() InviteRepository { return InviteRepository{d} }

// Run runs a whole unit of work in one transaction: it commits when work returns nil, and undoes
// everything when work returns an error or panics.
//
// When the database ends the transaction because of a deadlock, nothing of it was written, and work runs
// again from the start, up to 3 times. So work must read again whatever it decides on, set its results
// from scratch, and do nothing outside the database: no bcrypt, no HTTP, no log of something done.
//
// Inside another transaction it is a savepoint and runs once: a deadlock ends the whole transaction, so
// only the outermost Run can start again.
func (d *Database) Run(ctx context.Context, work func(tx *Database) error) error {
	if d.tx != nil {
		return d.savepoint(ctx, work)
	}

	for attempt := 1; ; attempt++ {
		err := d.transaction(ctx, work)

		if attempt == maxAttempts || !d.engine.isDeadlock(err) {
			return err
		}

		d.log.Debug("Deadlock; running the transaction again", "attempt", attempt+1)
	}
}

func (d *Database) transaction(ctx context.Context, work func(tx *Database) error) error {
	connection, err := d.borrow(ctx)
	if err != nil {
		return err
	}

	defer d.giveBack(connection)

	tx, err := connection.BeginTx(ctx, nil)
	if err != nil {
		return d.wrap(err)
	}

	// After the commit this does nothing. Its error is not news: the first one says what happened.
	defer func() { _ = tx.Rollback() }()

	if err := work(&Database{engine: d.engine, log: d.log, pool: d.pool, tx: tx}); err != nil {
		return err
	}

	return d.wrap(tx.Commit())
}

// savepoint runs work inside the transaction that is already open. Without it, an insert that a unique
// index refuses would end the whole transaction on PostgreSQL.
func (d *Database) savepoint(ctx context.Context, work func(tx *Database) error) error {
	nested := &Database{engine: d.engine, log: d.log, pool: d.pool, tx: d.tx, depth: d.depth + 1}
	name := fmt.Sprintf("dum_%d", nested.depth)

	if _, err := d.Execute(ctx, "SAVEPOINT "+name); err != nil {
		return err
	}

	if err := work(nested); err != nil {
		// A deadlock already ended the transaction and its savepoints, so this may fail too.
		_, _ = d.Execute(ctx, "ROLLBACK TO SAVEPOINT "+name)

		return err
	}

	_, err := d.Execute(ctx, "RELEASE SAVEPOINT "+name)

	return err
}

// borrow takes a connection from the pool. Only the wait has a limit, not what is done with it.
func (d *Database) borrow(ctx context.Context) (*sql.Conn, error) {
	ctx, cancel := context.WithTimeout(ctx, poolTimeout)
	defer cancel()

	connection, err := d.pool.Conn(ctx)

	return connection, d.wrap(err)
}

// giveBack returns a connection to the pool, which closes it by itself when it no longer works.
func (d *Database) giveBack(connection *sql.Conn) { _ = connection.Close() }

// use runs a statement on the transaction, or on a connection borrowed just for it.
func (d *Database) use(ctx context.Context, statement func(on executor) error) error {
	if d.tx != nil {
		return d.wrap(statement(d.tx))
	}

	connection, err := d.borrow(ctx)
	if err != nil {
		return err
	}

	defer d.giveBack(connection)

	return d.wrap(statement(connection))
}

// Execute runs a write and returns how many rows it matched, the ones that already had the new values
// included. The query has `?` for each argument.
func (d *Database) Execute(ctx context.Context, query string, args ...any) (int64, error) {
	var matched int64

	err := d.use(ctx, func(on executor) error {
		result, err := on.ExecContext(ctx, d.engine.rebind(query), d.arguments(args)...)
		if err != nil {
			return err
		}

		matched, err = result.RowsAffected()

		return err
	})

	return matched, err
}

// Query runs a query and calls scan for each row.
func (d *Database) Query(ctx context.Context, scan func(rows *sql.Rows) error, query string, args ...any) error {
	return d.use(ctx, func(on executor) error {
		rows, err := on.QueryContext(ctx, d.engine.rebind(query), d.arguments(args)...)
		if err != nil {
			return err
		}

		defer func() { _ = rows.Close() }()

		for rows.Next() {
			if err := scan(rows); err != nil {
				return err
			}
		}

		return rows.Err()
	})
}

// QueryRow runs a query and reads its only row into the destinations. With no row, the error is
// sql.ErrNoRows.
func (d *Database) QueryRow(ctx context.Context, destinations []any, query string, args ...any) error {
	found := false
	err := d.Query(ctx, func(rows *sql.Rows) error {
		found = true

		return rows.Scan(destinations...)
	}, query, args...)

	if err == nil && !found {
		return sql.ErrNoRows
	}

	return err
}

// arguments gives IDs and times the form that every engine stores the same way.
func (d *Database) arguments(values []any) []any {
	out := make([]any, len(values))

	for i, value := range values {
		switch value := value.(type) {
		case uuid.UUID:
			out[i] = d.engine.id(value)
		case time.Time:
			// The columns have microseconds. One would cut what is left and the other would round it.
			out[i] = value.UTC().Truncate(time.Microsecond)
		default:
			out[i] = value
		}
	}

	return out
}

// id reads an ID: PostgreSQL sends it as text, and MySQL as the 16 bytes of the column.
type id struct{ to *uuid.UUID }

// Scan implements sql.Scanner.
func (i id) Scan(value any) error {
	switch value := value.(type) {
	case []byte:
		if len(value) == len(i.to) {
			copy(i.to[:], value)

			return nil
		}
	case string:
		parsed, err := uuid.Parse(value)
		*i.to = parsed

		return err
	}

	return fmt.Errorf("an ID cannot be read from %T", value)
}

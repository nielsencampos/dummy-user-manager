package repository

import (
	"database/sql/driver"
	"time"
	"uuid"
)

// engine is what PostgreSQL and MySQL do differently. Everything else is written once, in the
// repositories, with `?` as the placeholder.
type engine interface {
	// name is for the log.
	name() string
	// connector opens connections that are already set up: see postgresql.go and mysql.go.
	connector() (driver.Connector, error)
	// rebind writes the placeholders of a query as the driver wants them.
	rebind(query string) string
	// lockRow is the clause that locks a user's row until the transaction ends.
	lockRow() string
	// id gives an ID the form its column takes.
	id(id uuid.UUID) any
	// contains is the condition "this column matches this LIKE pattern, in any case", with its arguments. It
	// gets the pattern as it was typed and in lowercase.
	contains(column, typed, lowered string) (condition string, patterns []any)
	// violates tells whether a unique index refused a write.
	violates(err error, index string) bool
	// isDeadlock tells whether the database ended the transaction because of a deadlock.
	isDeadlock(err error) bool
	// isMissingTable tells whether a query named a table that does not exist.
	isMissingTable(err error) bool
	// serverCode is the code of an error the server sent, such as "SQLSTATE 28P01", or "". The
	// message itself is never used: it may quote what the query wrote.
	serverCode(err error) string
}

// The pool, the same in both APIs. Replicas x maxConnections stays below the default limit of both
// databases (100 and 151).
const (
	maxConnections = 10
	// How long a request waits for a free connection, and the startup for the first one.
	poolTimeout = 30 * time.Second
	// How long one connection may take to open, login included.
	connectTimeout = 10 * time.Second
)

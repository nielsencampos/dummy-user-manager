package repository

import (
	"database/sql/driver"
	"errors"
	"maps"
	"strconv"
	"strings"
	"uuid"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgconn"
	"github.com/jackc/pgx/v5/stdlib"
)

// The SQLSTATE codes the API acts on.
const (
	pgUniqueViolation = "23505"
	pgDeadlock        = "40P01"
	pgUndefinedTable  = "42P01"
)

// optionsParameter is what `options` in the URL and PGOPTIONS become.
const optionsParameter = "options"

// postgreSQL is PostgreSQL, through pgx.
type postgreSQL struct{ address *pgx.ConnConfig }

func (postgreSQL) name() string { return "postgresql" }

// connector sets on each connection what the API counts on, whatever the server's defaults are.
func (e postgreSQL) connector() (driver.Connector, error) {
	address := e.address.Copy()
	address.DialFunc = dial
	address.RuntimeParams = maps.Clone(address.RuntimeParams)

	if address.RuntimeParams == nil {
		address.RuntimeParams = map[string]string{}
	}

	// Ignored as in the Python API, whose own settings take its place. Open says so in the log.
	delete(address.RuntimeParams, optionsParameter)

	address.RuntimeParams["timezone"] = "UTC"
	address.RuntimeParams["default_transaction_isolation"] = "read committed"

	return limitedConnector{stdlib.GetConnector(*address), connectTimeout}, nil
}

// rebind turns each `?` into $1, $2 and so on. No query of the API has a `?` of its own.
func (postgreSQL) rebind(query string) string {
	var out strings.Builder

	for number := 1; ; number++ {
		before, after, found := strings.Cut(query, "?")
		out.WriteString(before)

		if !found {
			return out.String()
		}

		out.WriteString("$" + strconv.Itoa(number))
		query = after
	}
}

// lockRow is not FOR UPDATE, which would also hold back the insert of a token of that user.
func (postgreSQL) lockRow() string { return "FOR NO KEY UPDATE" }

func (postgreSQL) id(id uuid.UUID) any { return id.String() }

// contains uses ILIKE, which follows the locale of the database, and that one may know fewer letters than this
// program: hence the pattern in lowercase. As typed is for a database whose locale is C, where ILIKE matches an
// accented letter only in the same case.
func (postgreSQL) contains(column, typed, lowered string) (condition string, patterns []any) {
	return "(" + column + " ILIKE ? OR " + column + " ILIKE ?)", []any{typed, lowered}
}

func (postgreSQL) violates(err error, index string) bool {
	var refused *pgconn.PgError

	return errors.As(err, &refused) && refused.Code == pgUniqueViolation && refused.ConstraintName == index
}

func (e postgreSQL) isDeadlock(err error) bool { return pgCode(err) == pgDeadlock }

func (e postgreSQL) isMissingTable(err error) bool { return pgCode(err) == pgUndefinedTable }

func (postgreSQL) serverCode(err error) string {
	if code := pgCode(err); code != "" {
		return "SQLSTATE " + code
	}

	return ""
}

// pgCode is the SQLSTATE of an error the server sent, or "".
func pgCode(err error) string {
	var refused *pgconn.PgError

	if errors.As(err, &refused) {
		return refused.Code
	}

	return ""
}

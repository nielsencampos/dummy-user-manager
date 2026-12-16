package repository

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"regexp"

	"dummy-user-manager/internal/config"
)

// SchemaRevision is the newest migration this code was written for. The migrations belong to the Python
// package (db/migrations/versions), and a test compares the two.
const SchemaRevision = "0004"

// The revisions are four digits, in order.
var revisionFormat = regexp.MustCompile(`^\d{4}$`)

// CheckSchema refuses a database whose schema is missing or older than this code. The API never creates
// nor changes a table.
//
// A newer schema is accepted, with a warning. In a rolling update the new version migrates first, and a
// pod of this one may still restart: refusing would take it out of service in the middle of the update. It
// is safe because a migration only adds, and what it removes waits for a later release (CLAUDE.md).
func (d *Database) CheckSchema(ctx context.Context) error {
	const howTo = "Run the migrations first, with the Python package or image: `migrate`."

	var found string

	err := d.QueryRow(ctx, []any{&found}, "SELECT version_num FROM alembic_version")

	switch {
	case d.engine.isMissingTable(err), errors.Is(err, sql.ErrNoRows):
		return &config.Error{Message: "The database has no schema. " + howTo}
	case err != nil:
		return err
	case !revisionFormat.MatchString(found):
		return &config.Error{Message: "The database has the schema of another application."}
	case found < SchemaRevision:
		return &config.Error{Message: fmt.Sprintf(
			"The database has an older schema: revision %s, and this version needs %s. %s",
			found, SchemaRevision, howTo,
		)}
	case found > SchemaRevision:
		d.log.Warn("The database has a newer schema than this version", "found", found, "expected", SchemaRevision)
	}

	return nil
}

package repository

import (
	"crypto/tls"
	"crypto/x509"
	"database/sql/driver"
	"errors"
	"net"
	"os"
	"strconv"
	"strings"
	"time"
	"uuid"

	"github.com/go-sql-driver/mysql"

	"dummy-user-manager/internal/config"
)

// The error numbers the API acts on.
const (
	mysqlDuplicate    = 1062
	mysqlMissingTable = 1146
	mysqlDeadlock     = 1213
)

// Strict, so a value that does not fit is an error and never a silent cut. No ANSI_QUOTES, no
// PIPES_AS_CONCAT and no NO_BACKSLASH_ESCAPES: each changes what a statement means.
const mysqlMode = "ONLY_FULL_GROUP_BY,STRICT_ALL_TABLES,NO_ZERO_IN_DATE,NO_ZERO_DATE," +
	"ERROR_FOR_DIVISION_BY_ZERO,NO_ENGINE_SUBSTITUTION"

// mySQL is MySQL, through go-sql-driver/mysql.
type mySQL struct{ address *config.MySQL }

func (mySQL) name() string { return "mysql" }

// connector sets on each connection what the API counts on, whatever the server's defaults are.
func (e mySQL) connector() (driver.Connector, error) {
	security, err := e.tls()
	if err != nil {
		return nil, err
	}

	settings := mysql.NewConfig()
	settings.User = e.address.User
	settings.Passwd = e.address.Password.Reveal()
	settings.Net = "tcp"
	settings.Addr = net.JoinHostPort(e.address.Host, strconv.Itoa(e.address.Port))
	settings.DBName = e.address.Name
	settings.DialFunc = dial
	settings.TLS = security // a server without TLS is then an error: mysql.ErrNoTLS
	settings.Logger = &mysql.NopLogger{}

	settings.ClientFoundRows = true // count the rows an UPDATE matched, as PostgreSQL does
	settings.ParseTime = true
	settings.Loc = time.UTC
	settings.Params = map[string]string{
		// MySQL's default is REPEATABLE READ, where a read after waiting for a lock may still return the
		// row as it was before. The rotation and the last admin check need the new one.
		"transaction_isolation": "'READ-COMMITTED'",
		"time_zone":             "'+00:00'",
		"sql_mode":              "'" + mysqlMode + "'",
	}

	if err := settings.Apply(mysql.Charset("utf8mb4", "utf8mb4_0900_bin")); err != nil {
		return nil, err
	}

	connector, err := mysql.NewConnector(settings)
	if err != nil {
		return nil, err
	}

	return limitedConnector{connector, connectTimeout}, nil
}

// tls is always on. With MYSQL_SSL_CA, the server's certificate and name are checked. Without it,
// whoever answers is trusted.
func (e mySQL) tls() (*tls.Config, error) {
	if e.address.CAFile == "" {
		//nolint:gosec // on purpose, and documented: the server's certificate is often its own
		return &tls.Config{MinVersion: tls.VersionTLS12, InsecureSkipVerify: true}, nil
	}

	invalid := &config.Error{Message: "MYSQL_SSL_CA has no CA certificate that can be read: '" + e.address.CAFile + "'."}

	certificate, err := os.ReadFile(e.address.CAFile)
	if err != nil {
		return nil, invalid
	}

	authorities := x509.NewCertPool()

	if !authorities.AppendCertsFromPEM(certificate) {
		return nil, invalid
	}

	return &tls.Config{MinVersion: tls.VersionTLS12, RootCAs: authorities, ServerName: e.address.Host}, nil
}

func (mySQL) rebind(query string) string { return query }

// lockRow is stronger than PostgreSQL's: it also holds back the insert of a token of that user, so
// nothing inserts one without this lock.
func (mySQL) lockRow() string { return "FOR UPDATE" }

func (mySQL) id(id uuid.UUID) any { return id[:] }

// contains keeps the pattern out of LOWER(): MySQL's leaves some capitals as they are and turns others into
// nothing. It is right for every letter that a name or an email may be stored with.
func (mySQL) contains(column, _, lowered string) (condition string, patterns []any) {
	return "LOWER(" + column + ") LIKE ?", []any{lowered}
}

func (mySQL) violates(err error, index string) bool {
	var refused *mysql.MySQLError

	// The message ends in `for key 'users.users_email_key'`, after the duplicated value.
	return errors.As(err, &refused) && refused.Number == mysqlDuplicate &&
		strings.HasSuffix(refused.Message, "."+index+"'")
}

func (mySQL) isDeadlock(err error) bool { return mysqlNumber(err) == mysqlDeadlock }

func (mySQL) isMissingTable(err error) bool { return mysqlNumber(err) == mysqlMissingTable }

func (mySQL) serverCode(err error) string {
	if number := mysqlNumber(err); number != 0 {
		return "MySQL error " + strconv.Itoa(int(number))
	}

	return ""
}

// mysqlNumber is the number of an error the server sent, or 0.
func mysqlNumber(err error) uint16 {
	var refused *mysql.MySQLError

	if errors.As(err, &refused) {
		return refused.Number
	}

	return 0
}

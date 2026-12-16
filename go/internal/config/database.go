package config

import (
	"net/url"
	"os"
	"slices"
	"strconv"
	"strings"

	"github.com/jackc/pgx/v5"
)

const mysqlPort = 3306

// Database is where the database is. Exactly one of the two addresses is set: the scheme of
// DATABASE_URL chose it.
type Database struct {
	PostgreSQL *pgx.ConnConfig
	MySQL      *MySQL
}

// MySQL has the parts of a MySQL URL, and the CA that signed the server's certificate.
type MySQL struct {
	Host     string
	Port     int
	User     string
	Password Secret
	Name     string
	CAFile   string // MYSQL_SSL_CA; empty to trust whoever answers, still with TLS
}

// The options of a PostgreSQL URL that libpq knows, and so the Python API takes, but pgx does not.
// pgx would send one to the server as a setting, and the server would refuse the connection.
var (
	// Nothing is lost without these: the API finds dead servers by itself (repository/dial.go), pgx
	// always speaks UTF-8, and neither compression nor GSS encryption is ever used.
	ignoredOptions = []string{
		"keepalives", "keepalives_idle", "keepalives_interval", "keepalives_count",
		"tcp_user_timeout", "client_encoding", "sslcompression", "gsslib", "gssdelegation",
	}
	// Ignoring one of these could connect to the wrong server, or with less security than asked.
	unsupportedOptions = []string{
		"hostaddr", "sslcrl", "sslcrldir", "requirepeer", "ssl_min_protocol_version",
		"ssl_max_protocol_version", "gssencmode", "replication", "load_balance_hosts",
		"scram_client_key", "scram_server_key", "oauth_issuer", "oauth_client_id",
		"oauth_client_secret", "oauth_scope", "sslkeylogfile",
	}
	// What may be left, as settings for the server, after pgx took its own options. libpq refuses any
	// other name. The last one comes from PGTZ, and the API replaces it with UTC.
	serverOptions = []string{"application_name", "options", "fallback_application_name", "timezone"}
)

func loadDatabase() (Database, error) {
	return ParseDatabase(
		strings.TrimSpace(os.Getenv("DATABASE_URL")), strings.TrimSpace(os.Getenv("MYSQL_SSL_CA")),
	)
}

// ParseDatabase reads a database URL. The CA file is for MySQL only, and may be empty.
func ParseDatabase(raw, caFile string) (Database, error) {
	switch {
	case raw == "":
		return Database{}, errorf(
			"DATABASE_URL is not set. Set it to postgresql://user:password@host:5432/database " +
				"or mysql://user:password@host:3306/database.",
		)
	case strings.HasPrefix(raw, "mysql://"):
		address, err := parseMySQL(raw, caFile)

		return Database{MySQL: address}, err
	case strings.HasPrefix(raw, "postgresql://"), strings.HasPrefix(raw, "postgres://"):
		address, err := parsePostgreSQL(raw)

		return Database{PostgreSQL: address}, err
	default:
		return Database{}, errorf(
			"DATABASE_URL must start with postgresql://, postgres:// or mysql://.",
		)
	}
}

// parsePostgreSQL reads a PostgreSQL URL with pgx, which also reads libpq's variables, such as
// PGSSLMODE and PGSSLROOTCERT.
func parsePostgreSQL(raw string) (*pgx.ConnConfig, error) {
	// pgx's own error quotes the URL, and it cannot always find the password to hide it.
	invalid := errorf(
		"DATABASE_URL is not a valid PostgreSQL URL: check its options, and URL-encode the " +
			"special characters of the password.",
	)

	parts, err := url.Parse(raw)
	if err != nil {
		return nil, invalid
	}

	options := parts.Query()

	for _, name := range ignoredOptions {
		options.Del(name)
	}

	// libpq's default, "prefer", goes on without GSS when the server has none.
	if mode := options.Get("gssencmode"); mode == "prefer" || mode == "disable" {
		options.Del("gssencmode")
	}

	for _, name := range unsupportedOptions {
		if options.Has(name) {
			return nil, errorf("DATABASE_URL has an option that the Go API does not support: %s.", name)
		}
	}

	parts.RawQuery = options.Encode()

	address, err := pgx.ParseConfig(parts.String())
	if err != nil {
		return nil, invalid
	}

	for name := range address.RuntimeParams {
		if !slices.Contains(serverOptions, name) {
			return nil, invalid
		}
	}

	if name, isSet := address.RuntimeParams["fallback_application_name"]; isSet {
		delete(address.RuntimeParams, "fallback_application_name")

		if address.RuntimeParams["application_name"] == "" {
			address.RuntimeParams["application_name"] = name
		}
	}

	return address, nil
}

func parseMySQL(raw, caFile string) (*MySQL, error) {
	// Nothing of the URL is quoted: a part read wrong may be the password.
	invalid := errorf(
		"DATABASE_URL is not a valid MySQL URL: it must be " +
			"mysql://user:password@host:3306/database, with the special characters of the password " +
			"URL-encoded.",
	)

	parts, err := url.Parse(raw)
	if err != nil || parts.User == nil {
		return nil, invalid
	}

	password, _ := parts.User.Password()
	address := &MySQL{
		Host:     parts.Hostname(),
		Port:     mysqlPort,
		User:     parts.User.Username(),
		Password: Secret(password),
		Name:     strings.TrimPrefix(parts.Path, "/"),
		CAFile:   caFile,
	}

	if port := parts.Port(); port != "" {
		if address.Port, err = strconv.Atoi(port); err != nil || address.Port < 1 || address.Port > maxPort {
			return nil, invalid
		}
	}

	if address.Host == "" || address.User == "" || address.Name == "" ||
		strings.Contains(address.Name, "/") || parts.Fragment != "" {
		return nil, invalid
	}

	// No option is taken, so that none is ignored in silence.
	if parts.RawQuery != "" {
		return nil, errorf(
			"DATABASE_URL takes no options for MySQL: for TLS with the server checked, set MYSQL_SSL_CA.",
		)
	}

	if caFile != "" {
		//nolint:gosec // the operator chooses the file
		if info, err := os.Stat(caFile); err != nil || !info.Mode().IsRegular() {
			return nil, errorf("MYSQL_SSL_CA must be a file with a CA certificate: '%s'.", caFile)
		}
	}

	return address, nil
}

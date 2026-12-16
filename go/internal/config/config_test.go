package config

import (
	"fmt"
	"log/slog"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
)

const (
	key      = "0123456789abcdef0123456789abcdef"
	pgURL    = "postgresql://dum:hidden@db:5432/dum"
	mysqlURL = "mysql://dum:hidden@db/dum"
)

// setEnv leaves only these variables set, of the ones that the API reads.
func setEnv(t *testing.T, variables map[string]string) {
	t.Helper()

	for _, name := range []string{
		"DATABASE_URL", "MYSQL_SSL_CA", "JWT_SECRET_KEY", "ACCESS_TOKEN_EXPIRE_MINUTES",
		"REFRESH_TOKEN_EXPIRE_DAYS", "MAX_LOGIN_ATTEMPTS", "BREACHED_PASSWORD_CHECK", "LOG_LEVEL", "HOST",
		"PORT", "ADMIN_NAME", "ADMIN_EMAIL", "ADMIN_PASSWORD", "PGSSLMODE", "PGSSLROOTCERT",
	} {
		t.Setenv(name, "") // so that it comes back after the test
		require.NoError(t, os.Unsetenv(name))
	}

	for name, value := range variables {
		t.Setenv(name, value)
	}
}

func TestDefaults(t *testing.T) {
	setEnv(t, map[string]string{"DATABASE_URL": " " + pgURL + " ", "JWT_SECRET_KEY": key, "HOST": ""})

	settings, err := Load()
	require.NoError(t, err)

	assert.Equal(t, slog.LevelInfo, settings.LogLevel)
	assert.Equal(t, "127.0.0.1", settings.Host)
	assert.Equal(t, 8000, settings.Port)
	assert.Equal(t, Auth{Secret(key), 15, 7}, settings.Auth)
	assert.Equal(t, BreachCheckEnforce, settings.BreachCheck)
	assert.Equal(t, 5, settings.MaxLoginAttempts)
	assert.Equal(t, "db", settings.Database.PostgreSQL.Host)
	assert.Nil(t, settings.Database.MySQL)
	assert.Nil(t, settings.Admin)
}

func TestEverythingSet(t *testing.T) {
	setEnv(t, map[string]string{
		"DATABASE_URL": "mysql://d%40m:p%2Fw%3A@[::1]:3307/dum", "JWT_SECRET_KEY": strings.Repeat("é", 32),
		"ACCESS_TOKEN_EXPIRE_MINUTES": "1", "REFRESH_TOKEN_EXPIRE_DAYS": "30", "MAX_LOGIN_ATTEMPTS": strings.Repeat("0", 5000) + "10",
		"BREACHED_PASSWORD_CHECK": " Warn ", "LOG_LEVEL": " warning ", "HOST": "0.0.0.0", "PORT": "65535",
		"ADMIN_NAME": "Ana Admin", "ADMIN_EMAIL": "ana@example.com", "ADMIN_PASSWORD": "Admin@1234",
	})

	settings, err := Load()
	require.NoError(t, err)

	assert.Equal(t, slog.LevelWarn, settings.LogLevel)
	assert.Equal(t, "0.0.0.0", settings.Host)
	assert.Equal(t, 65535, settings.Port)
	assert.Equal(t, 1, settings.Auth.AccessTokenMinutes)
	assert.Equal(t, 30, settings.Auth.RefreshTokenDays)
	assert.Equal(t, BreachCheckWarn, settings.BreachCheck)
	assert.Equal(t, 10, settings.MaxLoginAttempts)
	assert.Equal(t, MySQL{Host: "::1", Port: 3307, User: "d@m", Password: "p/w:", Name: "dum"}, *settings.Database.MySQL)
	assert.Equal(t, Admin{"Ana Admin", "ana@example.com", "Admin@1234"}, *settings.Admin)
}

// The messages are those of the Python API.
func TestWrongSettings(t *testing.T) {
	missingFile := filepath.Join(t.TempDir(), "missing.pem")

	for _, test := range []struct{ name, value, message string }{
		{"LOG_LEVEL", "", "LOG_LEVEL must be one of DEBUG, INFO, WARNING (any case), got ''."},
		{"LOG_LEVEL", "error", "LOG_LEVEL must be one of DEBUG, INFO, WARNING (any case), got 'error'."},
		{"PORT", "", "PORT must be a positive integer, got ''."},
		{"PORT", "0", "PORT must be a positive integer, got '0'."},
		{"PORT", "+80", "PORT must be a positive integer, got '+80'."},
		{"PORT", "65536", "PORT must be at most 65535, got '65536'."},
		{"JWT_SECRET_KEY", key[1:], "JWT_SECRET_KEY must be set to at least 32 characters. "},
		{"ACCESS_TOKEN_EXPIRE_MINUTES", "1.5", "ACCESS_TOKEN_EXPIRE_MINUTES must be a positive integer, got '1.5'."},
		{"REFRESH_TOKEN_EXPIRE_DAYS", "-1", "REFRESH_TOKEN_EXPIRE_DAYS must be a positive integer, got '-1'."},
		{"ACCESS_TOKEN_EXPIRE_MINUTES", "52560001", "ACCESS_TOKEN_EXPIRE_MINUTES must be at most 52560000, got '52560001'."},
		{"REFRESH_TOKEN_EXPIRE_DAYS", "36501", "REFRESH_TOKEN_EXPIRE_DAYS must be at most 36500, got '36501'."},
		{"MAX_LOGIN_ATTEMPTS", "99999999999999999999", "MAX_LOGIN_ATTEMPTS must be at most 2147483647, got '99999999999999999999'."},
		{"MAX_LOGIN_ATTEMPTS", strings.Repeat("9", 5000), "MAX_LOGIN_ATTEMPTS must be at most 2147483647, got '999"},
		{"MAX_LOGIN_ATTEMPTS", "²", "MAX_LOGIN_ATTEMPTS must be a positive integer, got '²'."},
		{"MAX_LOGIN_ATTEMPTS", " 5", "MAX_LOGIN_ATTEMPTS must be a positive integer, got ' 5'."},
		{"BREACHED_PASSWORD_CHECK", "", "BREACHED_PASSWORD_CHECK must be one of off, warn, enforce, got ''."},
		{"ADMIN_NAME", "Ana", "Set all of ADMIN_NAME, ADMIN_EMAIL, ADMIN_PASSWORD to create the first admin; missing: ADMIN_EMAIL, ADMIN_PASSWORD."},
		{"DATABASE_URL", " ", "DATABASE_URL is not set. Set it to postgresql://user:password@host:5432/database or mysql://user:password@host:3306/database."},
		{"DATABASE_URL", "sqlite://hidden", "DATABASE_URL must start with postgresql://, postgres:// or mysql://."},
		{"MYSQL_SSL_CA", missingFile, "MYSQL_SSL_CA must be a file with a CA certificate: '" + missingFile + "'."},
		{"MYSQL_SSL_CA", t.TempDir(), "MYSQL_SSL_CA must be a file with a CA certificate: "},
	} {
		t.Run(test.name+"="+test.value, func(t *testing.T) {
			variables := map[string]string{"DATABASE_URL": pgURL, "JWT_SECRET_KEY": key, test.name: test.value}

			if test.name == "MYSQL_SSL_CA" {
				variables["DATABASE_URL"] = mysqlURL
			}

			setEnv(t, variables)

			_, err := Load()

			var wrong *Error

			require.ErrorAs(t, err, &wrong)
			assert.Contains(t, wrong.Message, test.message)
		})
	}
}

// Whatever is wrong with a URL, the message shows none of it: the part read wrong may be the password.
func TestWrongURLsAreNeverQuoted(t *testing.T) {
	const invalidPostgreSQL = "DATABASE_URL is not a valid PostgreSQL URL"

	const invalidMySQL = "DATABASE_URL is not a valid MySQL URL"

	for address, message := range map[string]string{
		"postgresql://dum:hidden%zz@db/dum":            invalidPostgreSQL,
		"postgresql://dum:hidden@db:hidden/dum":        invalidPostgreSQL,
		"postgresql://dum:x@db/dum?hidden=1":           invalidPostgreSQL,
		"postgresql://dum:hidden@db/dum?sslmode=maybe": invalidPostgreSQL,
		"postgresql://dum:hidden@db/dum?sslcrl=a.pem":  "DATABASE_URL has an option that the Go API does not support: sslcrl.",
		"mysql://db/dum":                            invalidMySQL,
		"mysql://dum:hidden@/dum":                   invalidMySQL,
		"mysql://dum:hidden@db":                     invalidMySQL,
		"mysql://dum:hidden@db/dum/hidden":          invalidMySQL,
		"mysql://dum:hidden@db:0/dum":               invalidMySQL,
		"mysql://dum:hidden@db:65536/dum":           invalidMySQL,
		"mysql://dum:hidden%@db/dum":                invalidMySQL,
		"mysql://dum:hidden#x@db/dum":               invalidMySQL,
		"mysql://dum:hidden@db/dum#hidden":          invalidMySQL,
		"mysql://dum:hidden@db/dum?ssl-mode=hidden": "DATABASE_URL takes no options for MySQL: for TLS with the server checked, set MYSQL_SSL_CA.",
	} {
		_, err := ParseDatabase(address, "")

		require.ErrorContains(t, err, message, address)
		assert.NotContains(t, err.Error(), "hidden")
	}
}

// A URL that works with the Python API works here: these options are libpq's, and pgx does not know them.
func TestOptionsOfLibpq(t *testing.T) {
	t.Setenv("PGTZ", "Asia/Tokyo")

	database, err := ParseDatabase(
		"postgres://dum:a%40b@one:1,two:2/dum?keepalives_idle=60&tcp_user_timeout=1&gssencmode=prefer&"+
			"client_encoding=utf8&connect_timeout=3&sslmode=require&fallback_application_name=dum", "",
	)
	require.NoError(t, err)

	address := database.PostgreSQL
	assert.Equal(t, "a@b", address.Password)
	assert.Equal(t, "one", address.Host)
	assert.NotNil(t, address.TLSConfig)
	assert.Equal(t, map[string]string{"application_name": "dum", "timezone": "Asia/Tokyo"}, address.RuntimeParams)
}

func TestSecretsDoNotPrint(t *testing.T) {
	var log strings.Builder

	settings := struct{ Key Secret }{"hidden"}
	slog.New(slog.NewTextHandler(&log, nil)).Info("settings", "key", settings.Key, "all", settings)

	for _, text := range []string{
		fmt.Sprint(settings), fmt.Sprintf("%+v %#v %s %q", settings, settings, settings.Key, settings.Key), log.String(),
	} {
		assert.NotContains(t, text, `"hidden"`)
		assert.NotContains(t, strings.ReplaceAll(text, "[hidden]", ""), "hidden")
	}

	assert.Equal(t, "hidden", settings.Key.Reveal())
}

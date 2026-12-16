package repository_test

import (
	"bytes"
	"context"
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/pem"
	"math/big"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
	"github.com/testcontainers/testcontainers-go"

	"dummy-user-manager/internal/config"
	"dummy-user-manager/internal/dbtest"
	"dummy-user-manager/internal/repository"
)

// authority is a CA of the tests.
type authority struct {
	certificate *x509.Certificate
	key         *ecdsa.PrivateKey
	file        string
}

func encode(kind string, content []byte) []byte {
	return pem.EncodeToMemory(&pem.Block{Type: kind, Bytes: content})
}

func newAuthority(t *testing.T) authority {
	t.Helper()

	key, err := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	require.NoError(t, err)

	template := &x509.Certificate{
		SerialNumber: big.NewInt(1), Subject: pkix.Name{CommonName: "Test CA"}, IsCA: true,
		BasicConstraintsValid: true, KeyUsage: x509.KeyUsageCertSign,
		NotBefore: time.Now().Add(-time.Hour), NotAfter: time.Now().Add(time.Hour),
	}
	content, err := x509.CreateCertificate(rand.Reader, template, template, key.Public(), key)
	require.NoError(t, err)

	certificate, err := x509.ParseCertificate(content)
	require.NoError(t, err)

	file := filepath.Join(t.TempDir(), "ca.pem")
	require.NoError(t, os.WriteFile(file, encode("CERTIFICATE", content), 0o600))

	return authority{certificate, key, file}
}

// issue makes the certificate of a server whose only name is localhost.
func (a authority) issue(t *testing.T) (certificate, key []byte) {
	t.Helper()

	private, err := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	require.NoError(t, err)

	template := &x509.Certificate{
		SerialNumber: big.NewInt(2), Subject: pkix.Name{CommonName: "localhost"}, DNSNames: []string{"localhost"},
		ExtKeyUsage: []x509.ExtKeyUsage{x509.ExtKeyUsageServerAuth},
		NotBefore:   time.Now().Add(-time.Hour), NotAfter: time.Now().Add(time.Hour),
	}
	content, err := x509.CreateCertificate(rand.Reader, template, a.certificate, private.Public(), a.key)
	require.NoError(t, err)

	encoded, err := x509.MarshalPKCS8PrivateKey(private)
	require.NoError(t, err)

	return encode("CERTIFICATE", content), encode("PRIVATE KEY", encoded)
}

// file puts a file in a container.
func file(path string, mode int64, content []byte) testcontainers.ContainerFile {
	return testcontainers.ContainerFile{Reader: bytes.NewReader(content), ContainerFilePath: path, FileMode: mode}
}

// connect opens a pool. Open tries again until the limit, so a refusal takes all of it.
func connect(t *testing.T, databaseURL, caFile string) error {
	t.Helper()

	return connectWithin(t, 3*time.Second, databaseURL, caFile)
}

func connectWithin(t *testing.T, limit time.Duration, databaseURL, caFile string) error {
	t.Helper()

	address, err := config.ParseDatabase(databaseURL, caFile)
	require.NoError(t, err)

	ctx, cancel := context.WithTimeout(t.Context(), limit)
	defer cancel()

	database, err := repository.Open(ctx, address, dbtest.Quiet)
	if err != nil {
		return err
	}

	return database.Close()
}

func assertReason(t *testing.T, expected string, err error) {
	t.Helper()

	var failure *repository.Error

	require.ErrorAs(t, err, &failure)
	assert.Equal(t, expected, failure.Reason)
}

const (
	untrusted = "the server's certificate is not trusted"
	wrongName = "the server's certificate is for another name"
)

func TestPostgreSQLWithTLS(t *testing.T) {
	ca, other := newAuthority(t), newAuthority(t)
	certificate, key := ca.issue(t)

	// The server refuses a key that others can read, so it is copied by its own user before it starts.
	port := dbtest.StartPostgreSQL(t, testcontainers.WithFiles(
		file("/tls/server.crt", 0o644, certificate), file("/tls/server.key", 0o644, key),
		file("/docker-entrypoint-initdb.d/tls.sh", 0o755, []byte(
			"install -m 600 /tls/server.key \"$PGDATA/server.key\"\n"+
				"install -m 600 /tls/server.crt \"$PGDATA/server.crt\"\n"+
				"echo 'ssl = on' >> \"$PGDATA/postgresql.conf\"\n",
		)),
	))
	target := func(host string) string { return "postgresql://test:test@" + host + ":" + port + "/test" }

	t.Setenv("PGSSLMODE", "verify-full")
	t.Setenv("PGSSLROOTCERT", ca.file)

	require.NoError(t, connectWithin(t, time.Minute, target("localhost"), ""))
	assertReason(t, wrongName, connect(t, target("127.0.0.1"), ""))

	t.Setenv("PGSSLROOTCERT", other.file)
	assertReason(t, untrusted, connect(t, target("localhost"), ""))
}

func TestMySQLWithTLS(t *testing.T) {
	ca, other := newAuthority(t), newAuthority(t)
	certificate, key := ca.issue(t)

	port := dbtest.StartMySQL(
		t,
		testcontainers.WithFiles(
			file("/tls/server.crt", 0o644, certificate), file("/tls/server.key", 0o644, key),
		),
		testcontainers.WithCmd("--ssl-cert=/tls/server.crt", "--ssl-key=/tls/server.key"),
	)
	target := func(host string) string { return "mysql://root:test@" + host + ":" + port + "/test" }

	require.NoError(t, connectWithin(t, time.Minute, target("localhost"), ca.file))
	assertReason(t, wrongName, connect(t, target("127.0.0.1"), ca.file))
	assertReason(t, untrusted, connect(t, target("localhost"), other.file))
	require.NoError(t, connectWithin(t, time.Minute, target("127.0.0.1"), ""), "with no CA, whoever answers is trusted")

	notACertificate := filepath.Join(t.TempDir(), "ca.pem")
	require.NoError(t, os.WriteFile(notACertificate, []byte("nothing"), 0o600))

	err := connect(t, target("localhost"), notACertificate)
	assert.ErrorContains(t, err, "MYSQL_SSL_CA has no CA certificate that can be read")
}

// A MySQL server with no TLS is refused at once, every time.
func TestMySQLWithoutTLS(t *testing.T) {
	port := dbtest.StartMySQL(t, testcontainers.WithCmd("--tls-version="))
	started := time.Now()

	err := connectWithin(t, time.Minute, "mysql://root:test@127.0.0.1:"+port+"/test", "")

	assert.ErrorContains(t, err, "The MySQL server does not offer TLS")
	assert.Less(t, time.Since(started), 10*time.Second, "it does not try again")
}

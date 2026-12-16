package repository

import (
	"context"
	"crypto/tls"
	"crypto/x509"
	"database/sql/driver"
	"errors"
	"fmt"
	"io"
	"net"
	"syscall"
)

// What a repository answers when a query went well and the data says no.
var (
	ErrUserNotFound       = errors.New("user not found")
	ErrEmailAlreadyExists = errors.New("email already exists")
)

// Error is any other failure of the database. Its message never has the driver's own text, which may
// carry the host, the user or a value of the query. Unwrap gives the driver's error to the code, and
// nobody prints that one.
type Error struct {
	Reason string
	cause  error
}

func (e *Error) Error() string { return "database: " + e.Reason }

// Unwrap returns the driver's error.
func (e *Error) Unwrap() error { return e.cause }

// wrap turns a driver's error into one that is safe to print. One that is safe already stays as it is.
func (d *Database) wrap(err error) error {
	var safe *Error

	if err == nil || errors.As(err, &safe) {
		return err
	}

	return &Error{Reason: d.reason(err), cause: err}
}

// reason says what went wrong in words of ours.
func (d *Database) reason(err error) string {
	var (
		unknownHost *net.DNSError
		wrongName   x509.HostnameError
		untrusted   *tls.CertificateVerificationError
		system      syscall.Errno
		timeout     net.Error
	)

	code := d.engine.serverCode(err)

	switch {
	case code != "":
		return code
	case errors.As(err, &wrongName):
		return "the server's certificate is for another name"
	case errors.As(err, &untrusted):
		return "the server's certificate is not trusted"
	case errors.As(err, &unknownHost):
		return "unknown host"
	case errors.Is(err, context.Canceled):
		return "canceled"
	case errors.Is(err, context.DeadlineExceeded), errors.As(err, &timeout) && timeout.Timeout():
		return "timeout"
	case errors.As(err, &system):
		return system.Error()
	case errors.Is(err, driver.ErrBadConn), errors.Is(err, io.EOF), errors.Is(err, io.ErrUnexpectedEOF):
		return "connection lost"
	default:
		return fmt.Sprintf("%T", err)
	}
}

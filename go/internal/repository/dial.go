package repository

import (
	"context"
	"database/sql/driver"
	"net"
	"syscall"
	"time"
)

// A server that vanished (a node lost, a network cut) is given up in about 10 seconds. The system's
// defaults take minutes when a query was sent, and hours when one waits for its answer. A slow query is
// not affected: the system of a slow server still answers the probes.
const (
	keepAliveIdle     = 5 * time.Second
	keepAliveInterval = 2 * time.Second
	keepAliveProbes   = 3
	// How long data that was sent may go without being acknowledged.
	unacknowledgedTimeout = 10 * time.Second
)

// dial opens the TCP connection of both drivers, with the options above.
func dial(ctx context.Context, network, address string) (net.Conn, error) {
	dialer := net.Dialer{
		KeepAliveConfig: net.KeepAliveConfig{
			Enable:   true,
			Idle:     keepAliveIdle,
			Interval: keepAliveInterval,
			Count:    keepAliveProbes,
		},
		Control: func(network, _ string, connection syscall.RawConn) error {
			if network == "unix" {
				return nil
			}

			var err error

			if controlErr := connection.Control(func(socket uintptr) {
				err = setUnacknowledgedTimeout(socket, unacknowledgedTimeout)
			}); controlErr != nil {
				return controlErr
			}

			return err
		},
	}

	return dialer.DialContext(ctx, network, address)
}

// limitedConnector limits how long a connection may take to open, login included, so a server that
// accepts connections and never answers does not hold anybody. The limit ends there: after the login,
// a slow query is not an error.
type limitedConnector struct {
	driver.Connector

	limit time.Duration
}

// Connect opens a connection, or gives up at the limit.
func (c limitedConnector) Connect(ctx context.Context) (driver.Conn, error) {
	ctx, cancel := context.WithTimeout(ctx, c.limit)
	defer cancel()

	return c.Connector.Connect(ctx)
}

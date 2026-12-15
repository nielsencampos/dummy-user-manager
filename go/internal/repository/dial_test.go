package repository

import (
	"context"
	"database/sql"
	"net"
	"runtime"
	"strings"
	"syscall"
	"testing"
	"time"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"

	"dummy-user-manager/internal/config"
)

// silentServer accepts connections and never says anything.
func silentServer(t *testing.T) string {
	t.Helper()

	listener, err := (&net.ListenConfig{}).Listen(t.Context(), "tcp", "127.0.0.1:0")
	require.NoError(t, err)

	done := make(chan struct{})

	go func() {
		defer close(done)

		var open []net.Conn

		for {
			connection, err := listener.Accept()
			if err != nil {
				for _, connection := range open {
					_ = connection.Close()
				}

				return
			}

			open = append(open, connection)
		}
	}()

	t.Cleanup(func() {
		_ = listener.Close()

		<-done
	})

	return listener.Addr().String()
}

// A dead server is found by the options of the socket, so a slow query needs no limit.
func TestSocketOptions(t *testing.T) {
	if runtime.GOOS != "linux" {
		t.Skip("the numbers of the options are Linux's")
	}

	connection, err := dial(t.Context(), "tcp", silentServer(t))
	require.NoError(t, err)

	defer func() { _ = connection.Close() }()

	tcp, isTCP := connection.(*net.TCPConn)
	require.True(t, isTCP)

	raw, err := tcp.SyscallConn()
	require.NoError(t, err)

	options := map[string]struct{ level, option, expected int }{
		"keepalive":      {syscall.SOL_SOCKET, syscall.SO_KEEPALIVE, 1},
		"idle":           {syscall.IPPROTO_TCP, syscall.TCP_KEEPIDLE, 5},
		"interval":       {syscall.IPPROTO_TCP, syscall.TCP_KEEPINTVL, 2},
		"probes":         {syscall.IPPROTO_TCP, syscall.TCP_KEEPCNT, 3},
		"unacknowledged": {syscall.IPPROTO_TCP, 18, 10_000},
	}

	require.NoError(t, raw.Control(func(socket uintptr) {
		for name, option := range options {
			value, err := syscall.GetsockoptInt(int(socket), option.level, option.option)
			assert.NoError(t, err)
			assert.Equal(t, option.expected, value, name)
		}
	}))
}

// The login to a server that accepts connections and never answers has a limit.
func TestSilentServer(t *testing.T) {
	for _, scheme := range []string{"postgresql://", "mysql://"} {
		address, err := config.ParseDatabase(scheme+"dum:x@"+silentServer(t)+"/dum", "")
		require.NoError(t, err)

		var chosen engine = postgreSQL{address.PostgreSQL}

		if strings.HasPrefix(scheme, "mysql") {
			chosen = mySQL{address.MySQL}
		}

		connector, err := chosen.connector()
		require.NoError(t, err)

		limited, isLimited := connector.(limitedConnector)
		require.True(t, isLimited)
		assert.Equal(t, 10*time.Second, limited.limit)

		limited.limit = 300 * time.Millisecond
		pool := sql.OpenDB(limited)
		started := time.Now()

		require.Error(t, pool.PingContext(context.Background()))
		assert.Less(t, time.Since(started), 3*time.Second)
		require.NoError(t, pool.Close())
	}
}

package repository

import (
	"context"
	"database/sql"
	"net"
	"strings"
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
		assert.Less(t, time.Since(started), 8*time.Second)
		require.NoError(t, pool.Close())
	}
}

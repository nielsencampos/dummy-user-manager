package repository

import (
	"net"
	"syscall"
	"testing"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
)

// A dead server is found by the options of the socket, so a slow query needs no limit.
func TestSocketOptions(t *testing.T) {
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
		"unacknowledged": {syscall.IPPROTO_TCP, tcpUserTimeout, 10_000},
	}

	require.NoError(t, raw.Control(func(socket uintptr) {
		for name, option := range options {
			value, err := syscall.GetsockoptInt(int(socket), option.level, option.option)
			assert.NoError(t, err)
			assert.Equal(t, option.expected, value, name)
		}
	}))
}

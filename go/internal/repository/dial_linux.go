package repository

import (
	"syscall"
	"time"
)

// tcpUserTimeout is TCP_USER_TIMEOUT, from Linux's tcp.h. The syscall package does not name it.
const tcpUserTimeout = 18

func setUnacknowledgedTimeout(socket uintptr, limit time.Duration) error {
	return syscall.SetsockoptInt(int(socket), syscall.IPPROTO_TCP, tcpUserTimeout, int(limit.Milliseconds()))
}

//go:build !linux

package repository

import "time"

// Only Linux has this option. The keepalive still finds a dead server that owes an answer.
func setUnacknowledgedTimeout(uintptr, time.Duration) error { return nil }

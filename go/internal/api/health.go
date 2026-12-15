package api

import (
	"context"
	"errors"
	"net/http"
	"time"

	"dummy-user-manager/internal/repository"
)

// readinessTimeout is below the 3 seconds of the probe in the Helm chart, so the probe gets the 503.
const readinessTimeout = 2 * time.Second

var healthy = map[string]string{"status": "ok"}

// health tells that the process is up. It never touches the database.
func (*api) health(call) (reply, error) { return jsonReply(http.StatusOK, healthy) }

// ready tells whether the database answers.
func (a *api) ready(call call) (reply, error) {
	if err := a.readiness.check(call.request.Context()); err != nil {
		a.log.Warn("Not ready", "reason", reasonOf(err))

		return reply{}, &httpError{http.StatusServiceUnavailable, "Database unavailable."}
	}

	return jsonReply(http.StatusOK, healthy)
}

func reasonOf(err error) string {
	var failure *repository.Error

	switch {
	case errors.As(err, &failure):
		return failure.Reason
	case errors.Is(err, context.DeadlineExceeded):
		return "timeout"
	default:
		return "unknown"
	}
}

// readiness runs one query at a time, whatever the number of checks: the route is public, so a database that
// hangs must not cost a goroutine and a connection for each.
type readiness struct {
	ping func(ctx context.Context) error
	turn chan struct{} // holds one value while a query runs
}

func newReadiness(ping func(ctx context.Context) error) *readiness {
	return &readiness{ping: ping, turn: make(chan struct{}, 1)}
}

// check waits for its turn and for the answer, 2 seconds in all.
//
// The deadline is for who asked, not for the query. A query cut on each check would open a new connection
// every time, to a server that is only slow. The one left behind ends when the database answers, or when its
// connection is given up as dead (repository/dial.go), and until then the next checks wait in line.
func (r *readiness) check(ctx context.Context) error {
	waiting, cancel := context.WithTimeout(ctx, readinessTimeout)
	defer cancel()

	select {
	case r.turn <- struct{}{}:
	case <-waiting.Done():
		return waiting.Err()
	}

	answer := make(chan error, 1)

	go func() {
		defer func() { <-r.turn }()

		answer <- r.ping(context.WithoutCancel(ctx))
	}()

	select {
	case err := <-answer:
		return err
	case <-waiting.Done():
		return waiting.Err()
	}
}

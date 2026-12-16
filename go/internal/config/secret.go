package config

import "log/slog"

const hidden = "[hidden]"

// Secret is a text that never prints itself: not in an error, not in a log, not with %v. Reveal
// gives the real value, so every place that needs it is easy to find.
type Secret string

// Reveal returns the secret itself.
func (s Secret) Reveal() string { return string(s) }

// String hides the secret from fmt.
func (Secret) String() string { return hidden }

// GoString hides the secret from fmt's %#v.
func (Secret) GoString() string { return hidden }

// LogValue hides the secret from log/slog.
func (Secret) LogValue() slog.Value { return slog.StringValue(hidden) }

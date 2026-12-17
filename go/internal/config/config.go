// Package config reads every setting from the environment, once, on startup. The names, the defaults,
// the rules and the messages are those of the Python API (core/config.py and docs/contract.md).
package config

import (
	"errors"
	"fmt"
	"log/slog"
	"math"
	"os"
	"slices"
	"strconv"
	"strings"
	"unicode/utf8"
)

const (
	minSecretKeyLength = 32
	maxPort            = 65535
	// A hundred years: above what anybody means, and below where a date no longer exists.
	maxTokenDays     = 36_500
	maxTokenMinutes  = maxTokenDays * 24 * 60
	maxLoginAttempts = math.MaxInt32 // what the column of the count holds
)

// Error is a setting that is missing or wrong. It stops the startup, and its message names the
// variable. A secret is never quoted.
type Error struct{ Message string }

func (e *Error) Error() string { return e.Message }

func errorf(format string, values ...any) error {
	return &Error{Message: fmt.Sprintf(format, values...)}
}

// BreachCheckMode is what happens when a new password appears in a known data breach.
type BreachCheckMode string

// The modes of BREACHED_PASSWORD_CHECK.
const (
	BreachCheckOff     BreachCheckMode = "off"     // no check: nothing leaves the process
	BreachCheckWarn    BreachCheckMode = "warn"    // check, and only log a warning
	BreachCheckEnforce BreachCheckMode = "enforce" // check, and refuse the password
)

// Auth has the settings of the tokens.
type Auth struct {
	SecretKey          Secret // signs the access tokens (HS256)
	AccessTokenMinutes int
	RefreshTokenDays   int
}

// Admin is the optional first admin. The values are not checked here: they follow the rules of any
// other user.
type Admin struct {
	Name     string
	Email    string
	Password Secret
}

// Settings is everything the API reads from the environment.
type Settings struct {
	LogLevel         slog.Level
	Host             string
	Port             int
	Auth             Auth
	BreachCheck      BreachCheckMode
	MaxLoginAttempts int
	Database         Database
	Admin            *Admin // nil when no ADMIN_* variable is set
}

// Load reads and checks the settings. The first one that is wrong is the error.
func Load() (Settings, error) {
	var (
		settings Settings
		err      error
	)

	if settings.LogLevel, err = loadLogLevel(); err != nil {
		return Settings{}, err
	}

	if settings.Port, err = positiveInt("PORT", 8000, maxPort); err != nil {
		return Settings{}, err
	}

	// Empty is the default too: an empty host would listen on every interface.
	if settings.Host = os.Getenv("HOST"); settings.Host == "" {
		settings.Host = "127.0.0.1"
	}

	if settings.Auth, err = loadAuth(); err != nil {
		return Settings{}, err
	}

	if settings.BreachCheck, err = loadBreachCheck(); err != nil {
		return Settings{}, err
	}

	if settings.MaxLoginAttempts, err = positiveInt("MAX_LOGIN_ATTEMPTS", 5, maxLoginAttempts); err != nil {
		return Settings{}, err
	}

	if settings.Database, err = loadDatabase(); err != nil {
		return Settings{}, err
	}

	if settings.Admin, err = loadAdmin(); err != nil {
		return Settings{}, err
	}

	return settings, nil
}

// positiveInt reads a number above zero and not over a maximum, in ASCII digits only. Set but empty is an error.
func positiveInt(name string, fallback, maximum int) (int, error) {
	raw, isSet := os.LookupEnv(name)
	if !isSet {
		return fallback, nil
	}

	isDigit := func(r rune) bool { return r >= '0' && r <= '9' }
	number, err := strconv.Atoi(raw)
	isTooLarge := errors.Is(err, strconv.ErrRange) || number > maximum

	// Atoi also takes a sign, which is why the digits are checked.
	if err != nil && !isTooLarge || number <= 0 || strings.TrimFunc(raw, isDigit) != "" {
		return 0, errorf("%s must be a positive integer, got '%s'.", name, raw)
	}

	if isTooLarge {
		return 0, errorf("%s must be at most %d, got '%s'.", name, maximum, raw)
	}

	return number, nil
}

func loadLogLevel() (slog.Level, error) {
	raw, isSet := os.LookupEnv("LOG_LEVEL")
	if !isSet {
		return slog.LevelInfo, nil
	}

	switch strings.ToUpper(strings.TrimSpace(raw)) {
	case "DEBUG":
		return slog.LevelDebug, nil
	case "INFO":
		return slog.LevelInfo, nil
	case "WARNING":
		return slog.LevelWarn, nil
	default:
		return 0, errorf("LOG_LEVEL must be one of DEBUG, INFO, WARNING (any case), got '%s'.", raw)
	}
}

func loadAuth() (Auth, error) {
	key := os.Getenv("JWT_SECRET_KEY")

	if utf8.RuneCountInString(key) < minSecretKeyLength {
		return Auth{}, errorf(
			"JWT_SECRET_KEY must be set to at least %d characters. "+
				`Generate one with: python3 -c "import secrets; print(secrets.token_urlsafe(48))"`,
			minSecretKeyLength,
		)
	}

	minutes, err := positiveInt("ACCESS_TOKEN_EXPIRE_MINUTES", 15, maxTokenMinutes)
	if err != nil {
		return Auth{}, err
	}

	days, err := positiveInt("REFRESH_TOKEN_EXPIRE_DAYS", 7, maxTokenDays)
	if err != nil {
		return Auth{}, err
	}

	return Auth{SecretKey: Secret(key), AccessTokenMinutes: minutes, RefreshTokenDays: days}, nil
}

func loadBreachCheck() (BreachCheckMode, error) {
	raw, isSet := os.LookupEnv("BREACHED_PASSWORD_CHECK")
	if !isSet {
		return BreachCheckEnforce, nil
	}

	mode := BreachCheckMode(strings.ToLower(strings.TrimSpace(raw)))

	if !slices.Contains([]BreachCheckMode{BreachCheckOff, BreachCheckWarn, BreachCheckEnforce}, mode) {
		return "", errorf("BREACHED_PASSWORD_CHECK must be one of off, warn, enforce, got '%s'.", raw)
	}

	return mode, nil
}

func loadAdmin() (*Admin, error) {
	names := []string{"ADMIN_NAME", "ADMIN_EMAIL", "ADMIN_PASSWORD"}

	var missing []string

	for _, name := range names {
		if os.Getenv(name) == "" {
			missing = append(missing, name)
		}
	}

	switch len(missing) {
	case len(names):
		return nil, nil //nolint:nilnil // no variable set is not an error: there is no admin to create
	case 0:
		return &Admin{
			Name:     os.Getenv("ADMIN_NAME"),
			Email:    os.Getenv("ADMIN_EMAIL"),
			Password: Secret(os.Getenv("ADMIN_PASSWORD")),
		}, nil
	default:
		return nil, errorf(
			"Set all of %s to create the first admin; missing: %s.",
			strings.Join(names, ", "), strings.Join(missing, ", "),
		)
	}
}

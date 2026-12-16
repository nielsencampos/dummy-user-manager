package service

import (
	"crypto/rand"
	"unicode"
	"unicode/utf8"

	"golang.org/x/crypto/bcrypt"
)

const (
	// BcryptCost is the cost of every hash, the same as Python's. Go's own default is 10.
	BcryptCost = 12

	minPasswordLength = 8
	maxPasswordLength = 32
	// maxPasswordBytes is where bcrypt stops reading. Go's refuses to hash more, but compares the first 72
	// bytes of a longer password, which would then log in: so the length is checked before.
	maxPasswordBytes = 72
)

// hasher hashes and compares passwords. Both are slow on purpose, so never inside a transaction.
type hasher struct {
	cost int
	// compare is bcrypt's. The tests of the races replace it, to run something right after the check.
	compare func(hash, password []byte) error
	// dummy is the hash of a secret that nobody knows, for a login with an unknown email.
	dummy string
}

func newHasher(cost int) (*hasher, error) {
	h := &hasher{cost: cost, compare: bcrypt.CompareHashAndPassword}

	var err error
	h.dummy, err = h.hash(rand.Text())

	return h, err
}

func (h *hasher) hash(password string) (string, error) {
	hash, err := bcrypt.GenerateFromPassword([]byte(password), h.cost)

	return string(hash), err
}

// matches compares a password with a hash, in constant time. A password of more than 72 bytes is a wrong
// one: none is stored. Its first bytes are compared all the same: without the time of a comparison, the write
// that counts a wrong password would tell which emails exist.
func (h *hasher) matches(password, hash string) bool {
	start := password[:min(len(password), maxPasswordBytes)]
	isSame := h.compare([]byte(hash), []byte(start)) == nil

	return isSame && len(password) <= maxPasswordBytes
}

// IsStrongPassword tells whether a new password follows the rules: 8 to 32 characters, at most 72 bytes,
// with an uppercase letter, a lowercase letter, a digit and a special character, and no line feed.
func IsStrongPassword(password string) bool {
	var hasUpper, hasLower, hasDigit, hasSpecial bool

	for _, r := range password {
		switch {
		case r == '\n':
			return false
		case r >= 'A' && r <= 'Z':
			hasUpper = true
		case r >= 'a' && r <= 'z':
			hasLower = true
		case r >= '0' && r <= '9':
			hasDigit = true
		default:
			// Anything outside ASCII is special, and the digits of other alphabets are digits too.
			hasSpecial = true
			hasDigit = hasDigit || unicode.IsDigit(r)
		}
	}

	length := utf8.RuneCountInString(password)

	return length >= minPasswordLength && length <= maxPasswordLength && len(password) <= maxPasswordBytes &&
		hasUpper && hasLower && hasDigit && hasSpecial
}

package service

import (
	"regexp"
	"strings"
	"unicode"
)

// nameLetter is a letter of ASCII or Latin-1. The two gaps leave out the signs of multiplication and
// division, which sit among the letters.
const nameLetter = `[A-Za-zÀ-ÖØ-öø-ÿ]`

var namePattern = regexp.MustCompile(`^` + nameLetter + `+( ` + nameLetter + `+)+$`)

// NormalizeName trims a name and tells whether it has at least a first and a last name, letters only.
func NormalizeName(name string) (string, bool) {
	name = strings.TrimFunc(name, isSpace)

	return name, namePattern.MatchString(name)
}

// isSpace is Python's str.isspace: Unicode's spaces, and the separators U+001C to U+001F.
func isSpace(r rune) bool { return unicode.IsSpace(r) || r >= 0x1c && r <= 0x1f }

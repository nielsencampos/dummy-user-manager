package service

import (
	"regexp"
	"strings"
	"unicode"
	"unicode/utf8"
	"uuid"
)

const idDigits = 32

// hexNumber is how Python's int() takes hexadecimal digits: with underscores between them, one at a time.
var hexNumber = regexp.MustCompile(`^[0-9a-fA-F]+(?:_[0-9a-fA-F]+)*$`)

// ParseID reads an ID as Python's UUID() does, which takes spellings that uuid.Parse refuses: braces, `urn:`
// and `uuid:`, hyphens anywhere, and a plus sign, `0x`, underscores or digits of other alphabets in place of
// the leading zeros. The contract keeps them (api/cases/ids.json). A text that is not an ID belongs to nobody.
func ParseID(text string) (uuid.UUID, bool) {
	text = strings.ReplaceAll(strings.ReplaceAll(text, "urn:", ""), "uuid:", "")
	text = strings.ReplaceAll(strings.Trim(text, "{}"), "-", "")

	if utf8.RuneCountInString(text) != idDigits {
		return uuid.UUID{}, false
	}

	text = strings.TrimPrefix(strings.TrimSpace(strings.Map(asciiDigit, text)), "+")

	if digits := strings.TrimPrefix(strings.ToLower(text), "0x"); len(digits) < len(text) {
		text = strings.TrimPrefix(digits, "_")
	}

	if !hexNumber.MatchString(text) {
		return uuid.UUID{}, false
	}

	digits := strings.ReplaceAll(text, "_", "")
	id, err := uuid.Parse(strings.Repeat("0", idDigits-len(digits)) + digits)

	return id, err == nil
}

// asciiDigit gives a digit of any alphabet its ASCII form, and leaves the other characters alone.
func asciiDigit(r rune) rune {
	if r < utf8.RuneSelf || !unicode.IsDigit(r) {
		return r
	}

	// The digits of every alphabet are ten in a row, from 0 to 9.
	zero := r
	for r-zero < 9 && unicode.IsDigit(zero-1) {
		zero--
	}

	return '0' + r - zero
}

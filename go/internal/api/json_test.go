package api

import (
	"errors"
	"strings"
	"testing"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
)

// The encodings that Python's json finds by itself, with a mark at the start or without one.
func TestJSONEncodings(t *testing.T) {
	for name, content := range map[string]string{
		"UTF-8":                "{\"a\": \"\U0001f986\"}",
		"UTF-8 with a mark":    "\xef\xbb\xbf{\"a\": \"\U0001f986\"}",
		"UTF-16 little":        "{\x00\"\x00a\x00\"\x00:\x00\"\x00\x3e\xd8\x86\xdd\"\x00}\x00",
		"UTF-16 big, marked":   "\xfe\xff\x00{\x00\"\x00a\x00\"\x00:\x00\"\xd8\x3e\xdd\x86\x00\"\x00}",
		"UTF-16 big":           "\x00{\x00\"\x00a\x00\"\x00:\x00\"\xd8\x3e\xdd\x86\x00\"\x00}",
		"UTF-16 small, marked": "\xff\xfe{\x00\"\x00a\x00\"\x00:\x00\"\x00\x3e\xd8\x86\xdd\"\x00}\x00",
		"UTF-32 little":        "{\x00\x00\x00\"\x00\x00\x00a\x00\x00\x00\"\x00\x00\x00:\x00\x00\x00\"\x00\x00\x00\x86\xf9\x01\x00\"\x00\x00\x00}\x00\x00\x00",
		"UTF-32 big, marked":   "\x00\x00\xfe\xff\x00\x00\x00{\x00\x00\x00\"\x00\x00\x00a\x00\x00\x00\"\x00\x00\x00:\x00\x00\x00\"\x00\x01\xf9\x86\x00\x00\x00\"\x00\x00\x00}",
		"UTF-32 small, marked": "\xff\xfe\x00\x00{\x00\x00\x00\"\x00\x00\x00a\x00\x00\x00\"\x00\x00\x00:\x00\x00\x00\"\x00\x00\x00\x86\xf9\x01\x00\"\x00\x00\x00}\x00\x00\x00",
	} {
		value, err := parseJSON([]byte(content))

		require.NoError(t, err, name)
		assert.Equal(t, jsonObject{"a": jsonText("\U0001f986")}, value, name)
	}

	for name, content := range map[string]string{
		"odd UTF-16":       "\xff\xfe1",
		"odd UTF-32":       "\xff\xfe\x00\x001\x00",
		"beyond Unicode":   "\xff\xfe\x00\x00\x00\x00\x11\x00",
		"cut UTF-8":        "\"\xc3",
		"too deep":         strings.Repeat("[", maxJSONDepth+1),
		"too many numbers": strings.Repeat("1", maxJSONDigits+1),
	} {
		_, err := parseJSON([]byte(content))

		assert.ErrorIs(t, err, errUnreadableBody, name)
	}
}

// Where the error is, counted in characters as Python counts them.
func TestJSONErrors(t *testing.T) {
	for content, position := range map[string]int{
		"":               0,
		" ":              1,
		"nul":            0,
		"1 2":            2,
		"01":             1,
		"-":              0,
		"1.":             1,
		"[1,]":           2,
		"[1 2]":          3,
		`{"é" 1}`:        5,
		`{"a":1,}`:       6,
		`{a:1}`:          1,
		`"a`:             0,
		`"a\`:            0,
		`"\x"`:           1,
		`"\u12g4"`:       2,
		"\"\U0001f986\n": 2,
	} {
		_, err := parseJSON([]byte(content))

		var malformed *jsonSyntaxError

		if assert.ErrorAs(t, err, &malformed, content) {
			assert.Equal(t, position, malformed.position, content)
			assert.False(t, errors.Is(err, errUnreadableBody))
		}
	}
}

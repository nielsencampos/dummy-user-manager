package api

import (
	"encoding/binary"
	"errors"
	"math"
	"math/big"
	"strconv"
	"unicode/utf16"
	"unicode/utf8"
)

// The body of a request is read here, and not with encoding/json, because the contract has the exact answer
// to a malformed one: the position of the error is counted in characters, as Python's json does, and a few
// texts that one accepts the other refuses (NaN, a lone surrogate, UTF-16). This scanner was compared once with
// Python's on 1,200,000 random texts.

// The values of a JSON document: nil, bool, jsonText, jsonNumber, jsonArray and jsonObject.
type (
	// jsonText is a string, one rune for each character. A lone surrogate, such as "\ud800", stays as a rune
	// that no Go string can hold: the validation refuses it.
	jsonText []rune
	// jsonNumber is an integer of any size or, when integer is nil, a float.
	jsonNumber struct {
		integer *big.Int
		float   float64
	}
	jsonArray  []any
	jsonObject map[string]any
)

const (
	maxJSONDepth  = 10000
	maxJSONDigits = 4300 // Python refuses to read a longer integer
)

// errUnreadableBody is a body whose bytes are not text, or that is beyond the limits above.
var errUnreadableBody = errors.New("unreadable body")

// jsonSyntaxError is malformed JSON, at a position counted in characters.
type jsonSyntaxError struct{ position int }

func (e *jsonSyntaxError) Error() string { return "malformed JSON at " + strconv.Itoa(e.position) }

// parseJSON reads a document. The error is errUnreadableBody or a *jsonSyntaxError.
func parseJSON(body []byte) (value any, err error) {
	text, err := decodeText(body)
	if err != nil {
		return nil, err
	}

	// Inside the scanner an error is a panic, as in encoding/json: checking one after each character would
	// hide what the code does. It never leaves this function.
	defer func() {
		switch failure := recover().(type) {
		case nil:
		case scanFailure:
			value, err = nil, failure.err
		default:
			panic(failure)
		}
	}()

	scanner := jsonScanner{text: text}
	value, end := scanner.value(scanner.skipSpace(0))

	if end = scanner.skipSpace(end); end != len(text) {
		scanner.fail(end)
	}

	return value, nil
}

// decodeText finds the encoding by the first bytes, as Python's json.detect_encoding, and gives the
// characters.
func decodeText(b []byte) ([]rune, error) {
	little, big := binary.LittleEndian, binary.BigEndian
	startsWith := func(mark string) bool { return len(b) >= len(mark) && string(b[:len(mark)]) == mark }
	isZero := func(i int) bool { return i < len(b) && b[i] == 0 }

	switch {
	case startsWith("\xff\xfe\x00\x00"):
		return decodeUTF32(b[4:], little)
	case startsWith("\x00\x00\xfe\xff"):
		return decodeUTF32(b[4:], big)
	case startsWith("\xff\xfe"):
		return decodeUTF16(b[2:], little)
	case startsWith("\xfe\xff"):
		return decodeUTF16(b[2:], big)
	case startsWith("\xef\xbb\xbf"):
		return decodeUTF8(b[3:])
	case len(b) < 2 || len(b) == 3:
		return decodeUTF8(b)
	// With no mark, the zeros tell: JSON starts with an ASCII character.
	case isZero(0) && isZero(1) && len(b) >= 4:
		return decodeUTF32(b, big)
	case isZero(0):
		return decodeUTF16(b, big)
	case isZero(1) && isZero(2) && isZero(3):
		return decodeUTF32(b, little)
	case isZero(1):
		return decodeUTF16(b, little)
	default:
		return decodeUTF8(b)
	}
}

// decodeUTF8 also takes a surrogate written in three bytes, as Python's "surrogatepass".
func decodeUTF8(b []byte) ([]rune, error) {
	text := make([]rune, 0, len(b))

	for len(b) > 0 {
		r, size := utf8.DecodeRune(b)

		if r == utf8.RuneError && size <= 1 {
			isSurrogate := len(b) >= 3 && b[0] == 0xED && b[1] >= 0xA0 && b[1] <= 0xBF && b[2]&0xC0 == 0x80

			if !isSurrogate {
				return nil, errUnreadableBody
			}

			r, size = 0xD000|rune(b[1]&0x3F)<<6|rune(b[2]&0x3F), 3
		}

		text, b = append(text, r), b[size:]
	}

	return text, nil
}

func decodeUTF16(b []byte, order binary.ByteOrder) ([]rune, error) {
	if len(b)%2 != 0 {
		return nil, errUnreadableBody
	}

	text := make([]rune, 0, len(b)/2)

	for ; len(b) > 0; b = b[2:] {
		unit := rune(order.Uint16(b))

		// The second half of a pair joins the first.
		if last := len(text) - 1; last >= 0 {
			if joined := utf16.DecodeRune(text[last], unit); joined != utf8.RuneError {
				text[last] = joined

				continue
			}
		}

		text = append(text, unit)
	}

	return text, nil
}

func decodeUTF32(b []byte, order binary.ByteOrder) ([]rune, error) {
	if len(b)%4 != 0 {
		return nil, errUnreadableBody
	}

	text := make([]rune, 0, len(b)/4)

	for ; len(b) > 0; b = b[4:] {
		value := order.Uint32(b)

		if value > utf8.MaxRune {
			return nil, errUnreadableBody
		}

		text = append(text, rune(value))
	}

	return text, nil
}

// scanFailure carries an error from the scanner to parseJSON.
type scanFailure struct{ err error }

// jsonScanner reads a document from its characters. Each method takes the position where something starts and
// returns the position after it.
type jsonScanner struct {
	text  []rune
	depth int
}

func (*jsonScanner) fail(position int) { panic(scanFailure{&jsonSyntaxError{position}}) }

// at is the character at a position, or -1 after the end.
func (s *jsonScanner) at(i int) rune {
	if i < len(s.text) {
		return s.text[i]
	}

	return -1
}

func (s *jsonScanner) skipSpace(i int) int {
	for s.at(i) == ' ' || s.at(i) == '\t' || s.at(i) == '\n' || s.at(i) == '\r' {
		i++
	}

	return i
}

func (s *jsonScanner) skipDigits(i int) int {
	for s.at(i) >= '0' && s.at(i) <= '9' {
		i++
	}

	return i
}

func (s *jsonScanner) hasWord(i int, word string) bool {
	for offset, letter := range word {
		if s.at(i+offset) != letter {
			return false
		}
	}

	return true
}

func (s *jsonScanner) value(i int) (any, int) {
	switch first := s.at(i); first {
	case '"':
		return s.string(i)
	case '{', '[':
		s.depth++
		defer func() { s.depth-- }()

		if s.depth > maxJSONDepth {
			panic(scanFailure{errUnreadableBody})
		}

		if first == '{' {
			return s.object(i + 1)
		}

		return s.array(i + 1)
	}

	// Python's json also takes the last three.
	words := []struct {
		text  string
		value any
	}{
		{"null", nil},
		{"true", true},
		{"false", false},
		{"NaN", jsonNumber{float: math.NaN()}},
		{"Infinity", jsonNumber{float: math.Inf(1)}},
		{"-Infinity", jsonNumber{float: math.Inf(-1)}},
	}

	for _, word := range words {
		if s.hasWord(i, word.text) {
			return word.value, i + len(word.text)
		}
	}

	return s.number(i)
}

func (s *jsonScanner) number(start int) (any, int) {
	digits := start
	if s.at(digits) == '-' {
		digits++
	}

	end := s.skipDigits(digits)

	switch {
	case end == digits:
		s.fail(start)
	case s.at(digits) == '0':
		end = digits + 1 // a zero ends the number: what follows is an error of whoever called
	}

	count, isFloat := end-digits, false

	if s.at(end) == '.' {
		if fraction := s.skipDigits(end + 1); fraction > end+1 {
			end, isFloat = fraction, true
		}
	}

	if s.at(end) == 'e' || s.at(end) == 'E' {
		sign := end + 1
		if s.at(sign) == '+' || s.at(sign) == '-' {
			sign++
		}

		if exponent := s.skipDigits(sign); exponent > sign {
			end, isFloat = exponent, true
		}
	}

	text := string(s.text[start:end])

	if isFloat {
		float, _ := strconv.ParseFloat(text, 64) // too big is an infinity, as in Python

		return jsonNumber{float: float}, end
	}

	if count > maxJSONDigits {
		panic(scanFailure{errUnreadableBody})
	}

	integer, _ := new(big.Int).SetString(text, 10)

	return jsonNumber{integer: integer}, end
}

// string reads a text that starts with a quote.
func (s *jsonScanner) string(start int) (jsonText, int) {
	text := jsonText{}

	for i := start + 1; ; {
		switch r := s.at(i); {
		case r == -1:
			s.fail(start)
		case r == '"':
			return text, i + 1
		case r < ' ':
			s.fail(i)
		case r == '\\':
			if s.at(i+1) == -1 {
				s.fail(start)
			}

			r, i = s.escape(i + 1)
			text = append(text, r)
		default:
			text = append(text, r)
			i++
		}
	}
}

var jsonEscapes = map[rune]rune{
	'"': '"', '\\': '\\', '/': '/', 'b': '\b', 'f': '\f', 'n': '\n', 'r': '\r', 't': '\t',
}

// escape reads what comes after a backslash.
func (s *jsonScanner) escape(i int) (rune, int) {
	if s.at(i) != 'u' {
		r, isKnown := jsonEscapes[s.at(i)]

		if !isKnown {
			s.fail(i - 1)
		}

		return r, i + 1
	}

	r, ok := s.hex(i + 1)

	if !ok {
		s.fail(i)
	}

	i += 5

	// Two surrogates in a row are one character. A lone one stays.
	if s.at(i) == '\\' && s.at(i+1) == 'u' {
		if second, ok := s.hex(i + 2); ok {
			if joined := utf16.DecodeRune(r, second); joined != utf8.RuneError {
				return joined, i + 6
			}
		}
	}

	return r, i
}

// hex reads four hexadecimal digits.
func (s *jsonScanner) hex(start int) (rune, bool) {
	var value rune

	for i := start; i < start+4; i++ {
		switch r := s.at(i); {
		case r >= '0' && r <= '9':
			value = value<<4 | (r - '0')
		case r >= 'a' && r <= 'f':
			value = value<<4 | (r - 'a' + 10)
		case r >= 'A' && r <= 'F':
			value = value<<4 | (r - 'A' + 10)
		default:
			return 0, false
		}
	}

	return value, true
}

// object reads what comes after a `{`. Of two equal keys, the last one wins.
func (s *jsonScanner) object(i int) (any, int) {
	object := jsonObject{}

	if i = s.skipSpace(i); s.at(i) == '}' {
		return object, i + 1
	}

	for {
		if s.at(i) != '"' {
			s.fail(i)
		}

		key, end := s.string(i)

		if i = s.skipSpace(end); s.at(i) != ':' {
			s.fail(i)
		}

		object[string(key)], i = s.value(s.skipSpace(i + 1))

		var isLast bool
		if i, isLast = s.next(i, '}'); isLast {
			return object, i
		}
	}
}

// array reads what comes after a `[`.
func (s *jsonScanner) array(i int) (any, int) {
	array := jsonArray{}

	if i = s.skipSpace(i); s.at(i) == ']' {
		return array, i + 1
	}

	for {
		var value any

		value, i = s.value(i)
		array = append(array, value)

		var isLast bool
		if i, isLast = s.next(i, ']'); isLast {
			return array, i
		}
	}
}

// next goes past the comma after an item, to where the next one starts, or past the end of the list.
func (s *jsonScanner) next(i int, end rune) (position int, isLast bool) {
	i = s.skipSpace(i)

	if s.at(i) == end {
		return i + 1, true
	}

	if s.at(i) != ',' {
		s.fail(i)
	}

	comma := i

	if i = s.skipSpace(i + 1); s.at(i) == end {
		s.fail(comma) // a comma with nothing after it
	}

	return i, false
}

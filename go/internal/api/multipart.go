package api

import (
	"bytes"
	"slices"
	"strings"
	"unicode/utf8"
)

// The login's multipart body, read as the Python API reads it: Starlette 1.10 on python-multipart 0.0.34. Go's
// mime/multipart refuses bodies that python-multipart takes, such as one with no closing boundary, and takes some
// that it refuses, so the parser is a port of python-multipart's, for a body that is read whole.
// tests/test_go_matches_python.py sends both APIs random broken bodies: a bump of either library that changes an
// answer fails there.

const (
	// maxBoundary is python-multipart's longest boundary.
	maxBoundary = 256
	// maxPartHeaders and maxHeaderSize are python-multipart's limits on the headers of a part. Its limits on the
	// number of parts (1000) and on their size (1 MB) cannot be reached in a body of 16 KB.
	maxPartHeaders = 8
	maxHeaderSize  = 4096 + 128
)

var errInvalidMultipart = badRequest("Invalid multipart data.")

// formPart is one part that ended, with its closing boundary. A part that a body leaves open is not there.
type formPart struct {
	name   jsonText
	value  jsonText
	isFile bool // its Content-Disposition has a filename, even an empty one
	// isEmptyFile is a file input with no file chosen: no filename and no content. FastAPI takes it as not sent.
	isEmptyFile bool
}

// checkBoundary refuses a multipart body whose boundary is missing or too long.
func checkBoundary(parameters map[string]string) error {
	boundary, isSent := parameters["boundary"]

	switch {
	case !isSent:
		return badRequest("Missing boundary in multipart.")
	case len(boundary) > maxBoundary:
		return errInvalidMultipart
	default:
		return nil
	}
}

// readMultipart reads the parts of a multipart body whose boundary was checked.
func readMultipart(content []byte, parameters map[string]string) ([]formPart, error) {
	charset, isSent := parameters["charset"]
	if !isSent {
		charset = "utf-8"
	}

	reader := &multipartReader{
		body:      content,
		delimiter: []byte("\r\n--" + parameters["boundary"]),
		decode:    decoderOf(charset),
	}

	if err := reader.read(); err != nil {
		return nil, err
	}

	return reader.parts, nil
}

// multipartReader walks a body once, as python-multipart's state machine does. Reaching the end of the body
// anywhere is no error: what was open is dropped.
type multipartReader struct {
	body      []byte
	delimiter []byte // a CRLF, two hyphens and the boundary
	decode    func([]byte) jsonText
	parts     []formPart

	headers     int    // of the part being read
	disposition []byte // its last Content-Disposition, or nil
	current     formPart
}

func (m *multipartReader) read() error {
	body, i := m.body, 0

	// Line breaks at the start send the reader to the first hyphen, whatever is before it.
	if i < len(body) && (body[i] == '\r' || body[i] == '\n') {
		if i = bytes.IndexByte(body, '-'); i < 0 {
			return nil
		}
	}

	opening := m.delimiter[2:]
	matched := commonPrefix(body[i:], opening)

	switch {
	case i+matched == len(body):
		return nil
	case matched < len(opening):
		return errInvalidMultipart
	}

	i += len(opening)

	switch rest := body[i:]; {
	case len(rest) == 0:
		return nil
	case rest[0] != '-' && rest[0] != '\r':
		return errInvalidMultipart
	case len(rest) == 1:
		return nil
	case rest[0] == '-' && rest[1] == '-':
		return nil // a form with no field
	case rest[0] == '-' || rest[1] != '\n':
		return errInvalidMultipart
	}

	for i += 2; i >= 0; {
		var err error

		m.beginPart()

		if i, err = m.readHeaders(i); err != nil || i < 0 {
			return err
		}

		if i, err = m.readData(i); err != nil {
			return err
		}
	}

	return nil
}

func (m *multipartReader) beginPart() {
	m.headers = 0
	m.disposition = nil
	m.current = formPart{}
}

// readHeaders reads the headers of a part, from i, and gives where its content starts, or -1 at the end of the
// body.
func (m *multipartReader) readHeaders(i int) (int, error) {
	body := m.body

	for {
		rest := body[i:]

		switch {
		case len(rest) == 0:
			return -1, nil
		case bytes.HasPrefix(rest, []byte("\r\n")):
			return i + 2, m.endHeaders()
		case rest[0] == '\r':
			if len(rest) == 1 {
				return -1, nil
			}

			return 0, errInvalidMultipart
		}

		if m.headers++; m.headers > maxPartHeaders {
			return 0, errInvalidMultipart
		}

		name, value, next, err := readHeader(body, i)
		if err != nil || next < 0 {
			return -1, err
		}

		if string(bytes.ToLower(name)) == "content-disposition" {
			m.disposition = value
		}

		i = next
	}
}

// readHeader reads one header line, from i, and gives where the next one starts, or -1 at the end of the body.
// Only a space is skipped before the value, and a line feed alone is part of it.
func readHeader(body []byte, i int) (name, value []byte, next int, err error) {
	end, size := len(body), len(body)-i

	if colon := bytes.IndexByte(body[i:], ':'); colon >= 0 {
		end, size = i+colon, colon+1
	}

	name = body[i:end]

	switch {
	case size > maxHeaderSize || bytes.ContainsFunc(name, isNotToken):
		return nil, nil, 0, errInvalidMultipart
	case end == len(body):
		return nil, nil, -1, nil
	case len(name) == 0:
		return nil, nil, 0, errInvalidMultipart
	}

	start := end + 1
	for start < len(body) && body[start] == ' ' {
		start++
	}

	lineEnd := bytes.IndexByte(body[start:], '\r')
	if lineEnd < 0 {
		lineEnd = len(body) - start
	}

	size += start - end - 1 + lineEnd

	switch {
	case size > maxHeaderSize:
		return nil, nil, 0, errInvalidMultipart
	case start+lineEnd+1 >= len(body):
		return nil, nil, -1, nil
	case body[start+lineEnd+1] != '\n':
		return nil, nil, 0, errInvalidMultipart
	}

	return name, body[start : start+lineEnd], start + lineEnd + 2, nil
}

// isNotToken is what may not be in the name of a header (RFC 7230, section 3.2.6).
func isNotToken(r rune) bool {
	const token = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ!#$%&'*+-.^_`|~"

	return !strings.ContainsRune(token, r)
}

// endHeaders reads the Content-Disposition of the part.
func (m *multipartReader) endHeaders() error {
	_, options := parseOptionsHeader(string(m.disposition))

	name, hasName := options["name"]
	if !hasName {
		return badRequest(`The Content-Disposition header field "name" must be provided.`)
	}

	m.current.name = m.decode([]byte(name))
	filename, isFile := options["filename"]
	m.current.isFile = isFile
	m.current.isEmptyFile = isFile && filename == ""

	return nil
}

// readData reads the content of a part, from i, up to its closing boundary, and gives where the next part
// starts, or -1 at the end. A boundary followed by other text is content, and one followed by spaces or tabs
// still closes the part.
func (m *multipartReader) readData(i int) (int, error) {
	body, start := m.body, i

	for {
		found := bytes.Index(body[i:], m.delimiter)
		if found < 0 {
			return -1, nil
		}

		found += i
		after := body[found+len(m.delimiter):]

		switch {
		case bytes.HasPrefix(after, []byte("\r\n")):
			m.endPart(body[start:found])

			return found + len(m.delimiter) + 2, nil
		case len(after) == 0:
			return -1, nil
		case after[0] == ' ' || after[0] == '\t':
			return m.readPadding(body[start:found], len(body)-len(after)+1)
		case len(after) == 1 && (after[0] == '\r' || after[0] == '-'):
			return -1, nil
		case after[0] == '-' && after[1] == '-':
			m.endPart(body[start:found])

			return -1, nil // the closing boundary: what comes after it is ignored
		case after[0] == '\r' || after[0] == '-':
			i = len(body) - len(after) + 1
		default:
			i = len(body) - len(after)
		}
	}
}

// readPadding reads the spaces and tabs after a boundary, up to the line break that closes the part.
func (m *multipartReader) readPadding(data []byte, i int) (int, error) {
	for ; i < len(m.body); i++ {
		switch m.body[i] {
		case ' ', '\t':
			continue
		case '\r':
			switch {
			case i+1 == len(m.body):
				return -1, nil
			case m.body[i+1] != '\n':
				return 0, errInvalidMultipart
			}

			m.endPart(data)

			return i + 2, nil
		default:
			return 0, errInvalidMultipart
		}
	}

	return -1, nil
}

func (m *multipartReader) endPart(data []byte) {
	part := m.current

	if part.isFile {
		part.isEmptyFile = part.isEmptyFile && len(data) == 0
	} else {
		part.value = m.decode(data)
	}

	m.parts = append(m.parts, part)
}

func commonPrefix(text, prefix []byte) int {
	count := 0
	for count < len(text) && count < len(prefix) && text[count] == prefix[count] {
		count++
	}

	return count
}

// parseOptionsHeader reads a header such as Content-Type, as python-multipart's parse_options_header does: its
// value in lowercase, and its parameters. Each byte is a character of Latin-1. A parameter written as
// `name*=` is ignored, and one with no `=` has an empty value.
func parseOptionsHeader(value string) (string, map[string]string) {
	if !strings.Contains(value, ";") {
		return strings.Trim(latin1Lower(value), " \t"), nil
	}

	segments := splitParameters(value)
	options := map[string]string{}

	for _, segment := range segments[1:] {
		key, text, _ := strings.Cut(segment, "=")
		if strings.Contains(key, "*") {
			continue
		}

		if len(text) >= 2 && text[0] == '"' && text[len(text)-1] == '"' {
			text = strings.ReplaceAll(strings.ReplaceAll(text[1:len(text)-1], `\\`, `\`), `\"`, `"`)
		}

		// A full path, sent by Internet Explorer 6, becomes its last part.
		if key == "filename" && (len(text) >= 3 && text[1:3] == `:\` || strings.HasPrefix(text, `\\`)) {
			text = text[strings.LastIndex(text, `\`)+1:]
		}

		options[key] = text
	}

	return latin1Lower(segments[0]), options
}

// splitParameters splits a header at each `;` outside quotes, as python-multipart's _parseparam does, its
// way of counting quotes included. Each name before a `=` is put in lowercase.
func splitParameters(value string) []string {
	text := ";" + value

	var segments []string

	for start := 0; pyFind(text, ";", start) == start; {
		start++
		end := pyFind(text, ";", start)
		from, quotes := start, 0

		for end > 0 {
			quotes += pyCount(text, `"`, from, end) - pyCount(text, `\"`, from, end)
			if quotes%2 == 0 {
				break
			}

			end, from = from, pyFind(text, ";", end+1)
		}

		if end < 0 {
			end = len(text)
		}

		segment := text[start:end]
		if equals := strings.IndexByte(segment, '='); equals >= 0 {
			segment = latin1Lower(strings.TrimRight(segment[:equals], " \t")) + "=" +
				strings.TrimLeft(segment[equals+1:], " \t")
		}

		segments = append(segments, strings.Trim(segment, " \t"))
		start = end
	}

	return segments
}

// pySlice gives the bounds of text[start:end] as Python takes them: a negative one counts from the end.
func pySlice(text string, start, end int) (from, to int) {
	bound := func(index int) int {
		if index < 0 {
			index += len(text)
		}

		return min(max(index, 0), len(text))
	}

	return bound(start), bound(end)
}

// pyFind is Python's str.find(sub, start).
func pyFind(text, sub string, start int) int {
	from, _ := pySlice(text, start, len(text))
	if start > len(text) {
		return -1
	}

	if found := strings.Index(text[from:], sub); found >= 0 {
		return from + found
	}

	return -1
}

// pyCount is Python's str.count(sub, start, end).
func pyCount(text, sub string, start, end int) int {
	from, to := pySlice(text, start, end)
	if from >= to {
		return 0
	}

	return strings.Count(text[from:to], sub)
}

// latin1Lower puts in lowercase the capital letters of Latin-1, as Python's str.lower does for that range.
func latin1Lower(text string) string {
	out := []byte(text)

	for i, b := range out {
		if b >= 'A' && b <= 'Z' || b >= 0xc0 && b <= 0xde && b != 0xd7 {
			out[i] = b + 0x20
		}
	}

	return string(out)
}

// decoderOf gives the decoding of the charset of a multipart body, as Python looks it up. Python knows more
// charsets than these three: the rest decode as Latin-1 here, which docs/contract.md leaves outside the contract.
// A text that the charset cannot decode is read as Latin-1 too, as Starlette does.
func decoderOf(charset string) func([]byte) jsonText {
	name := normalizeEncoding(charset)

	codec, isAlias := encodingAliases[name]

	switch {
	case isAlias:
	case slices.Contains([]string{"utf_8", "ascii", "latin_1"}, name):
		codec = name // the name of the module itself, which no alias with a dot reaches
	default:
		codec = encodingAliases[strings.ReplaceAll(name, ".", "_")]
	}

	return func(text []byte) jsonText {
		switch {
		case codec == "utf_8" && utf8.Valid(text):
			return jsonText(string(text))
		case codec == "ascii" && !bytes.ContainsFunc(text, func(r rune) bool { return r >= utf8.RuneSelf }):
			return jsonText(string(text))
		}

		decoded := make(jsonText, len(text))
		for i, b := range text {
			decoded[i] = rune(b)
		}

		return decoded
	}
}

// normalizeEncoding is the name of an encoding as CPython looks it up: its letters and digits of ASCII and its
// dots, in lowercase, with one underscore for each run of anything else between them.
func normalizeEncoding(name string) string {
	var out strings.Builder

	separated := false

	for i := range len(name) {
		b := name[i]

		if b >= '0' && b <= '9' || b >= 'a' && b <= 'z' || b >= 'A' && b <= 'Z' || b == '.' {
			if separated && out.Len() > 0 {
				out.WriteByte('_')
			}

			out.WriteByte(latin1Lower(string(b))[0])

			separated = false
		} else {
			separated = true
		}
	}

	return out.String()
}

// encodingAliases are the other names of UTF-8, ASCII and Latin-1 in Python 3.15's encodings module, the image's.
// Python 3.13 does not know csutf8.
var encodingAliases = map[string]string{
	"cp65001": "utf_8", "csutf8": "utf_8", "u8": "utf_8", "utf": "utf_8", "utf8": "utf_8",
	"utf8_ucs2": "utf_8", "utf8_ucs4": "utf_8",

	"646": "ascii", "ansi_x3.4_1968": "ascii", "ansi_x3.4_1986": "ascii",
	"ansi_x3_4_1968": "ascii", "cp367": "ascii", "csascii": "ascii", "ibm367": "ascii", "iso646_us": "ascii",
	"iso_646.irv_1991": "ascii", "iso_ir_6": "ascii", "us": "ascii", "us_ascii": "ascii",

	"8859": "latin_1", "cp819": "latin_1", "csisolatin1": "latin_1", "ibm819": "latin_1",
	"iso8859": "latin_1", "iso8859_1": "latin_1", "iso_8859_1": "latin_1", "iso_8859_1_1987": "latin_1",
	"iso_ir_100": "latin_1", "l1": "latin_1", "latin": "latin_1", "latin1": "latin_1",
}

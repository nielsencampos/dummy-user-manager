package api

import (
	"strings"
	"testing"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
)

// Each answer is the one Starlette 1.10 gives, with python-multipart 0.0.34. tests/test_go_matches_python.py
// compares the two APIs on random bodies; these name what each branch of the port is for.
func TestMultipartAsPythonReadsIt(t *testing.T) {
	type part struct {
		name, value string
		file, empty bool
	}

	for _, test := range []struct {
		name, contentType, body, err string
		parts                        []part
	}{
		{name: "whole", body: "--XX\r\nContent-Disposition: form-data; name=\"u\"\r\n\r\nv\r\n--XX--", parts: []part{{name: "u", value: "v"}}},
		{name: "no closing boundary", body: "--XX\r\nContent-Disposition: form-data; name=\"u\"\r\n\r\nv\r\n--XX\r\nContent-Disposition: form-data; name=\"p\"\r\n\r\nv", parts: []part{{name: "u", value: "v"}}},
		{name: "closing boundary cut", body: "--XX\r\nContent-Disposition: form-data; name=\"u\"\r\n\r\nv\r\n--X", parts: []part{}},
		{name: "empty name", body: "--XX\r\nContent-Disposition: form-data; name=\"\"\r\n\r\nv\r\n--XX--", parts: []part{{name: "", value: "v"}}},
		{name: "name with no value", body: "--XX\r\nContent-Disposition: form-data; name\r\n\r\nv\r\n--XX--", parts: []part{{name: "", value: "v"}}},
		{name: "attachment", body: "--XX\r\nContent-Disposition: attachment; NAME=u\r\n\r\nv\r\n--XX--", parts: []part{{name: "u", value: "v"}}},
		{name: "no disposition", body: "--XX\r\nX-A: 1\r\n\r\nv\r\n--XX--", err: "The Content-Disposition header field \"name\" must be provided."},
		{name: "no headers", body: "--XX\r\n\r\nv\r\n--XX--", err: "The Content-Disposition header field \"name\" must be provided."},
		{name: "name*", body: "--XX\r\nContent-Disposition: form-data; name*=utf-8''u\r\n\r\nv\r\n--XX--", err: "The Content-Disposition header field \"name\" must be provided."},
		{name: "empty filename", body: "--XX\r\nContent-Disposition: form-data; name=\"u\"; filename=\"\"\r\n\r\n\r\n--XX--", parts: []part{{name: "u", file: true, empty: true}}},
		{name: "empty filename with content", body: "--XX\r\nContent-Disposition: form-data; name=\"u\"; filename=\"\"\r\n\r\nv\r\n--XX--", parts: []part{{name: "u", file: true, empty: false}}},
		{name: "full path", body: "--XX\r\nContent-Disposition: form-data; name=\"u\"; filename=\"C:\\\"\r\n\r\n\r\n--XX--", parts: []part{{name: "u", file: true, empty: true}}},
		{name: "file", body: "--XX\r\nContent-Disposition: form-data; name=\"u\"; filename=\"a\"\r\n\r\n\r\n--XX--", parts: []part{{name: "u", file: true, empty: false}}},
		{name: "junk before", body: "\r\nxyz--XX\r\nContent-Disposition: form-data; name=\"u\"\r\n\r\nv\r\n--XX--", parts: []part{{name: "u", value: "v"}}},
		{name: "junk first", body: "xyz\r\n--XX\r\nContent-Disposition: form-data; name=\"u\"\r\n\r\nv\r\n--XX--", err: "Invalid multipart data."},
		{name: "line feed and no hyphen", body: "\n\n\n", parts: []part{}},
		{name: "padding", body: "--XX\r\nContent-Disposition: form-data; name=\"u\"\r\n\r\nv\r\n--XX \t\r\nContent-Disposition: form-data; name=\"p\"\r\n\r\nv\r\n--XX--", parts: []part{{name: "u", value: "v"}, {name: "p", value: "v"}}},
		{name: "ends in padding", body: "--XX\r\nContent-Disposition: form-data; name=\"u\"\r\n\r\nv\r\n--XX \t", parts: []part{}},
		{name: "ends after padding and CR", body: "--XX\r\nContent-Disposition: form-data; name=\"u\"\r\n\r\nv\r\n--XX \r", parts: []part{}},
		{name: "padding and CR alone", body: "--XX\r\nContent-Disposition: form-data; name=\"u\"\r\n\r\nv\r\n--XX \rx", err: "Invalid multipart data."},
		{name: "ends after a boundary and CR", body: "--XX\r\nContent-Disposition: form-data; name=\"u\"\r\n\r\nv\r\n--XX\r", parts: []part{}},
		{name: "ends after a boundary and a hyphen", body: "--XX\r\nContent-Disposition: form-data; name=\"u\"\r\n\r\nv\r\n--XX-", parts: []part{}},
		{name: "bad padding", body: "--XX\r\nContent-Disposition: form-data; name=\"u\"\r\n\r\nv\r\n--XX x\r\n", err: "Invalid multipart data."},
		{name: "boundary in content", body: "--XX\r\nContent-Disposition: form-data; name=\"u\"\r\n\r\nv\r\n--XXy\r\n--XX-y\r\n--XX\rz\r\n--XX--", parts: []part{{name: "u", value: "v\r\n--XXy\r\n--XX-y\r\n--XX\rz"}}},
		{name: "after the end", body: "--XX\r\nContent-Disposition: form-data; name=\"u\"\r\n\r\nv\r\n--XX--junk\r\n--XX\r\n", parts: []part{{name: "u", value: "v"}}},
		{name: "empty form", body: "--XX--", parts: []part{}},
		{name: "bad opening", body: "--XY\r\n", err: "Invalid multipart data."},
		{name: "opening cut", body: "--X", parts: []part{}},
		{name: "opening then x", body: "--XXx", err: "Invalid multipart data."},
		{name: "opening then -x", body: "--XX-x", err: "Invalid multipart data."},
		{name: "opening then CR x", body: "--XX\rx", err: "Invalid multipart data."},
		{name: "header without colon", body: "--XX\r\nNo-Colon\r\n\r\nv\r\n--XX--", err: "Invalid multipart data."},
		{name: "header name with space", body: "--XX\r\nBad Name: 1\r\n\r\nv\r\n--XX--", err: "Invalid multipart data."},
		{name: "empty header name", body: "--XX\r\n: 1\r\n\r\nv\r\n--XX--", err: "Invalid multipart data."},
		{name: "CR alone after header", body: "--XX\r\nX: 1\rz\r\n\r\nv\r\n--XX--", err: "Invalid multipart data."},
		{name: "CR alone ends headers", body: "--XX\r\nContent-Disposition: form-data; name=u\r\n\rz", err: "Invalid multipart data."},
		{name: "nine headers", body: "--XX\r\n" + strings.Repeat("X: 1\r\n", 8) + "Content-Disposition: form-data; name=u\r\n\r\nv\r\n--XX--", err: "Invalid multipart data."},
		{name: "eight headers", body: "--XX\r\n" + strings.Repeat("X: 1\r\n", 7) + "Content-Disposition: form-data; name=u\r\n\r\nv\r\n--XX--", parts: []part{{name: "u", value: "v"}}},
		{name: "long header", body: "--XX\r\nContent-Disposition: form-data; name=u; x=" + strings.Repeat("a", 4200) + "\r\n\r\nv\r\n--XX--", err: "Invalid multipart data."},
		{name: "line feed in a value", body: "--XX\r\nContent-Disposition: form-data; name=u\nX: y\r\n\r\nv\r\n--XX--", parts: []part{{name: "u\nX: y", value: "v"}}},
		{name: "tab before a value", body: "--XX\r\nContent-Disposition:\tform-data; name=u\r\n\r\nv\r\n--XX--", parts: []part{{name: "u", value: "v"}}},
		{name: "two names", body: "--XX\r\nContent-Disposition: form-data; name=a; name=u\r\n\r\nv\r\n--XX--", parts: []part{{name: "u", value: "v"}}},
		{name: "two dispositions", body: "--XX\r\nContent-Disposition: form-data; name=a\r\ncontent-disposition: form-data; name=u\r\n\r\nv\r\n--XX--", parts: []part{{name: "u", value: "v"}}},
		{name: "latin-1 value", body: "--XX\r\nContent-Disposition: form-data; name=\"u\"\r\n\r\nv\xe9\r\n--XX--", parts: []part{{name: "u", value: "v\u00e9"}}},
		{name: "utf-8 value", body: "--XX\r\nContent-Disposition: form-data; name=\"u\"\r\n\r\nv\xc3\xa9\r\n--XX--", parts: []part{{name: "u", value: "v\u00e9"}}},
		{name: "latin-1 charset", contentType: "multipart/form-data; boundary=XX; charset=latin1", body: "--XX\r\nContent-Disposition: form-data; name=\"u\"\r\n\r\nv\xc3\xa9\r\n--XX--", parts: []part{{name: "u", value: "v\u00c3\u00a9"}}},
		{name: "unknown charset", contentType: "multipart/form-data; boundary=XX; charset=nothing", body: "--XX\r\nContent-Disposition: form-data; name=\"u\"\r\n\r\nv\xc3\xa9\r\n--XX--", parts: []part{{name: "u", value: "v\u00c3\u00a9"}}},
		{name: "ascii charset", contentType: "multipart/form-data; boundary=XX; charset=US-ASCII", body: "--XX\r\nContent-Disposition: form-data; name=\"u\"\r\n\r\nv\xc3\xa9\r\n--XX--", parts: []part{{name: "u", value: "v\u00c3\u00a9"}}},
		{name: "empty boundary", contentType: "multipart/form-data; boundary=", body: "--\r\nContent-Disposition: form-data; name=\"u\"\r\n\r\nv\r\n----", parts: []part{{name: "u", value: "v"}}},
	} {
		contentType := test.contentType
		if contentType == "" {
			contentType = "multipart/form-data; boundary=XX"
		}

		kind, parameters := parseOptionsHeader(contentType)
		require.Equal(t, "multipart/form-data", kind, test.name)
		require.NoError(t, checkBoundary(parameters), test.name)

		parts, err := readMultipart([]byte(test.body), parameters)

		if test.err != "" {
			var refused *httpError

			require.ErrorAs(t, err, &refused, test.name)
			assert.Equal(t, test.err, refused.detail, test.name)

			continue
		}

		require.NoError(t, err, test.name)

		read := []part{}
		for _, each := range parts {
			read = append(read, part{string(each.name), string(each.value), each.isFile, each.isEmptyFile})
		}

		assert.Equal(t, append([]part{}, test.parts...), read, test.name)
	}
}

// The parameters of a header, as python-multipart's parse_options_header gives them.
func TestParseOptionsHeader(t *testing.T) {
	for value, want := range map[string]struct {
		kind    string
		options map[string]string
	}{
		"":                           {"", nil},
		" Multipart/Form-Data\t":     {"multipart/form-data", nil},
		"A; B=1; c":                  {"a", map[string]string{"b": "1", "c": ""}},
		"form-data; NAME = u":        {"form-data", map[string]string{"name": "u"}},
		"form-data; name*=utf-8''u":  {"form-data", map[string]string{}},
		`x; name="a;b"; y="\\\"q"`:   {"x", map[string]string{"name": "a;b", "y": `\"q`}},
		`x; filename="C:\dir\a.txt"`: {"x", map[string]string{"filename": "a.txt"}},
		`x; filename="\\host\a"`:     {"x", map[string]string{"filename": `\host\a`}},
		`x; filename=\\host\a`:       {"x", map[string]string{"filename": "a"}},
		"x; name=\"1":                {"x", map[string]string{"name": "\"1"}},
		"\xc0; \xc9=\xc9":            {"\xe0", map[string]string{"\xe9": "\xc9"}},
	} {
		kind, options := parseOptionsHeader(value)

		assert.Equal(t, want.kind, kind, value)
		assert.Equal(t, want.options, options, value)
	}
}

// The quotes of _parseparam are counted in a way of their own: whatever the text, it ends.
func TestSplitParametersEnds(t *testing.T) {
	alphabet := []string{";", "\"", "\\", "a", "="}

	var walk func(prefix string, left int)

	walk = func(prefix string, left int) {
		assert.NotEmpty(t, splitParameters(prefix))

		if left > 0 {
			for _, letter := range alphabet {
				walk(prefix+letter, left-1)
			}
		}
	}

	walk("", 7)
}

// The charset of a multipart body is looked up as CPython looks it up.
func TestCharsets(t *testing.T) {
	for charset, want := range map[string]string{
		"utf-8": "\u00e9", "UTF8": "\u00e9", "--utf--8--": "\u00e9", "utf\xe98": "\u00e9", "utf.8": "\u00c3\u00a9",
		"u\xb5tf8": "\u00c3\u00a9", "csutf8": "\u00e9", "Latin-1": "\u00c3\u00a9", "US-ASCII": "\u00c3\u00a9",
		"ansi_x3.4-1968": "\u00c3\u00a9", "nothing": "\u00c3\u00a9", "": "\u00c3\u00a9",
	} {
		assert.Equal(t, want, string(decoderOf(charset)([]byte("\xc3\xa9"))), charset)
	}

	assert.Equal(t, "abc", string(decoderOf("ascii")([]byte("abc"))))
}

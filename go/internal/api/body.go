package api

import (
	"errors"
	"io"
	"net/http"
	"net/url"
	"strings"
	"unicode/utf8"
)

const (
	// maxBodySize is the limit of any body. A body is read before its token is checked, so anybody can send one, and
	// JSON takes many times its size in memory: five requests of 1 MB at once were enough to kill a pod of 256 MB.
	// The largest request of the contract has less than 5 KB.
	maxBodySize = 16 * 1024
	// maxFormFields is the limit of a form, as Starlette's. A multipart one with so many is over maxBodySize.
	maxFormFields = 1000
)

// httpError is an answer that is not the one the client hoped for. Its detail is a text, or a list of
// problems.
type httpError struct {
	status int
	detail any
}

func (e *httpError) Error() string { return http.StatusText(e.status) }

// errBodyTooLarge is the answer to a body over maxBodySize.
var errBodyTooLarge = &httpError{http.StatusRequestEntityTooLarge, "The request body is over 16 KB."}

func badRequest(detail string) error { return &httpError{http.StatusBadRequest, detail} }

func unprocessable(problems ...problem) error {
	return &httpError{http.StatusUnprocessableEntity, problems}
}

// body is what a request carries, read but not yet validated.
type body struct {
	isEmpty bool
	value   any
}

// limitBody refuses a body over maxBodySize. One that says its size is refused before anything else, whatever
// the route. One that does not (chunked) is refused by readBody, once too much of it was read.
func (a *api) limitBody(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.ContentLength > maxBodySize {
			a.sendError(w, r, errBodyTooLarge)

			return
		}

		r.Body = http.MaxBytesReader(w, r.Body, maxBodySize)
		next.ServeHTTP(w, r)
	})
}

func readBody(content io.Reader) ([]byte, error) {
	text, err := io.ReadAll(content)

	var tooLarge *http.MaxBytesError

	switch {
	case errors.As(err, &tooLarge):
		return nil, errBodyTooLarge
	case err != nil:
		return nil, badRequest("There was an error parsing the body")
	}

	return text, nil
}

// readJSONBody reads the body of a route that takes JSON. What is malformed is an answer already, before the
// token is checked. What has another content type is just a text, which the validation refuses.
func readJSONBody(r *http.Request) (body, error) {
	content, err := readBody(r.Body)

	switch {
	case err != nil:
		return body{}, err
	case len(content) == 0:
		return body{isEmpty: true}, nil
	case !isJSON(r.Header.Get("Content-Type")):
		return body{value: jsonText(string(content))}, nil
	}

	value, err := parseJSON(content)

	var malformed *jsonSyntaxError

	switch {
	case errors.As(err, &malformed):
		return body{}, unprocessable(
			problem{"json_invalid", []any{"body", malformed.position}, "JSON decode error"},
		)
	case err != nil:
		return body{}, badRequest("There was an error parsing the body")
	}

	return body{value: value}, nil
}

// isJSON takes application/json and application/*+json, with any parameter.
func isJSON(contentType string) bool {
	contentType, _, _ = strings.Cut(contentType, ";")
	kind, subtype, _ := strings.Cut(strings.ToLower(strings.TrimSpace(contentType)), "/")

	return kind == "application" && !strings.Contains(subtype, "/") &&
		(subtype == "json" || strings.HasSuffix(subtype, "+json"))
}

// validateJSON checks the fields of a JSON body.
func (b body) validateJSON(fields []field) (values, error) {
	if b.isEmpty {
		return nil, unprocessable(problem{"missing", []any{"body"}, "Field required"})
	}

	object, isObject := b.value.(jsonObject)
	if !isObject {
		return nil, unprocessable(problem{
			"model_attributes_type", []any{"body"},
			"Input should be a valid dictionary or object to extract fields from",
		})
	}

	accepted, problems := validate(object, "body", fields)
	if len(problems) > 0 {
		return nil, unprocessable(problems...)
	}

	return accepted, nil
}

// validateQuery checks the fields of the query.
func validateQuery(r *http.Request, fields []field) (values, error) {
	if fields == nil {
		return nil, nil //nolint:nilnil // this route takes no query: whatever came is ignored
	}

	input, _ := readPairs(r.URL.RawQuery)

	accepted, problems := validate(input, "query", fields)
	if len(problems) > 0 {
		return nil, unprocessable(problems...)
	}

	return accepted, nil
}

// readForm reads the body of the login and checks its fields. A field sent empty was not sent, and neither was a
// file input with no file chosen. Of two fields with one name the last one counts.
func readForm(r *http.Request, fields []field) (values, error) {
	input := map[string]any{}

	contentType, parameters := parseOptionsHeader(r.Header.Get("Content-Type"))

	switch contentType {
	case "application/x-www-form-urlencoded":
		pairs, err := readURLEncoded(r.Body)
		if err != nil {
			return nil, err
		}

		input = pairs
	case "multipart/form-data":
		parts, err := readMultipartBody(r.Body, parameters)
		if err != nil {
			return nil, err
		}

		for _, part := range parts {
			switch {
			case part.isEmptyFile:
				input[string(part.name)] = jsonText{}
			case part.isFile:
				input[string(part.name)] = uploadedFile{}
			default:
				input[string(part.name)] = part.value
			}
		}
	}

	for name, value := range input {
		if text, isText := value.(jsonText); isText && len(text) == 0 {
			delete(input, name)
		}
	}

	accepted, problems := validate(input, "body", fields)
	if len(problems) > 0 {
		return nil, unprocessable(problems...)
	}

	return accepted, nil
}

func readURLEncoded(content io.Reader) (map[string]any, error) {
	text, err := readBody(content)
	if err != nil {
		return nil, err
	}

	input, count := readPairs(string(text))

	if count > maxFormFields {
		return nil, badRequest("Too many fields. Maximum number of fields is 1000.")
	}

	return input, nil
}

// readPairs reads `name=value&...`, of a form or of a query. Of two equal names the last one wins, and `;`
// separates nothing.
func readPairs(text string) (input map[string]any, count int) {
	input = map[string]any{}

	for pair := range strings.SplitSeq(text, "&") {
		if pair == "" {
			continue
		}

		count++

		name, value, _ := strings.Cut(pair, "=")
		input[unescape(name)] = jsonText(unescape(value))
	}

	return input, count
}

// unescape reads the percent escapes as Python's unquote_plus does: a broken one stays as it is, where
// url.QueryUnescape refuses the whole text. Bytes that are not UTF-8 become U+FFFD.
func unescape(text string) string {
	var out strings.Builder

	for i := 0; i < len(text); i++ {
		switch text[i] {
		case '+':
			out.WriteByte(' ')
		case '%':
			if i+3 <= len(text) {
				if decoded, err := url.PathUnescape(text[i : i+3]); err == nil {
					out.WriteString(decoded)
					i += 2

					continue
				}
			}

			out.WriteByte('%')
		default:
			out.WriteByte(text[i])
		}
	}

	return replaceInvalid(out.String())
}

// replaceInvalid puts a U+FFFD in place of what is not UTF-8, as Python does: one for each byte, but a single one
// for a character that was cut. strings.ToValidUTF8 puts one for a whole run of bytes.
func replaceInvalid(text string) string {
	var out strings.Builder

	for len(text) > 0 {
		r, size := utf8.DecodeRuneInString(text)

		if r == utf8.RuneError && size == 1 {
			for size < len(text) && !utf8.FullRuneInString(text[:size+1]) {
				size++
			}
		}

		out.WriteRune(r)
		text = text[size:]
	}

	return out.String()
}

// pathText gives a part of the path, such as user_id, as it was sent.
func pathText(r *http.Request, name string) string { return replaceInvalid(r.PathValue(name)) }

// uploadedFile is in place of the content of a file: no field of the login takes one.
type uploadedFile struct{}

// readMultipartBody checks the boundary, then reads the body and its parts. Python refuses a missing or long
// boundary before it reads the body.
func readMultipartBody(content io.Reader, parameters map[string]string) ([]formPart, error) {
	if err := checkBoundary(parameters); err != nil {
		return nil, err
	}

	text, err := readBody(content)
	if err != nil {
		return nil, err
	}

	return readMultipart(text, parameters)
}

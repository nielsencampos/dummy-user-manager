package api

import (
	"fmt"
	"math"
	"math/big"
	"regexp"
	"slices"
	"strings"
	"unicode"
	"unicode/utf16"

	"dummy-user-manager/internal/service"
)

// The errors here have the types, the texts and the order of Pydantic's, which are part of the contract.

// problem is one thing wrong with a request, in the form of the contract. It never quotes the input.
type problem struct {
	Type     string `json:"type"`
	Location []any  `json:"loc"`
	Message  string `json:"msg"`
}

// refusal is why a value is not accepted. nil is an accepted value.
type refusal struct{ kind, message string }

// check reads one value of a request: it gives the value to use, or why it is refused.
type check func(value any) (any, *refusal)

// field is one value that a route takes, in a body, a form or a query.
type field struct {
	name     string
	required bool
	nullable bool // null is the same as a field that was not sent
	check    check
}

// values are the accepted fields of a request, by name. A field that was not sent is not there.
type values map[string]any

// text gives a text field, or "" when it was not sent.
func (v values) text(name string) string {
	text, _ := v[name].(string)

	return text
}

// integer gives a number, or another one when it was not sent.
func (v values) integer(name string, otherwise int) int {
	if number, isSent := v[name].(int); isSent {
		return number
	}

	return otherwise
}

// validate checks every field, in the order of the list, and reports every problem at once.
func validate(input map[string]any, place string, fields []field) (values, []problem) {
	accepted := values{}

	var problems []problem

	for _, field := range fields {
		value, isSent := input[field.name]

		if value == nil && field.nullable || !isSent && !field.required {
			continue
		}

		refused := &refusal{"missing", "Field required"}

		if isSent {
			accepted[field.name], refused = field.check(value)
		}

		if refused != nil {
			problems = append(problems, problem{refused.kind, []any{place, field.name}, refused.message})
		}
	}

	return accepted, problems
}

func valueError(message string) *refusal { return &refusal{"value_error", "Value error, " + message} }

// readText takes a text that a Go string can hold.
func readText(value any) (jsonText, *refusal) {
	text, isText := value.(jsonText)

	switch {
	case !isText:
		return nil, &refusal{"string_type", "Input should be a valid string"}
	case hasHalfCharacter(text):
		return nil, &refusal{
			"string_unicode", "Input should be a valid string, unable to parse raw data as a unicode string",
		}
	default:
		return text, nil
	}
}

// hasHalfCharacter finds a lone surrogate, such as "\ud800" in JSON, which only a text of JSON can have.
func hasHalfCharacter(text jsonText) bool { return slices.ContainsFunc(text, utf16.IsSurrogate) }

// checkLength counts characters, not bytes. A maximum of 0 is none.
func checkLength(text jsonText, least, most int) *refusal {
	characters := func(count int) string {
		if count == 1 {
			return "1 character"
		}

		return fmt.Sprintf("%d characters", count)
	}

	switch {
	case len(text) < least:
		return &refusal{"string_too_short", "String should have at least " + characters(least)}
	case most > 0 && len(text) > most:
		return &refusal{"string_too_long", "String should have at most " + characters(most)}
	default:
		return nil
	}
}

// textField takes a text of a certain length that passes the rule, when there is one.
func textField(least, most int, rule func(text string) (string, *refusal)) check {
	return func(value any) (any, *refusal) {
		text, refused := readText(value)
		if refused == nil {
			refused = checkLength(text, least, most)
		}

		if refused != nil || rule == nil {
			return string(text), refused
		}

		return rule(string(text))
	}
}

func nameRule(text string) (string, *refusal) {
	name, ok := service.NormalizeName(text)
	if !ok {
		return "", valueError("Name must contain at least a first and last name, using letters only.")
	}

	return name, nil
}

func emailRule(text string) (string, *refusal) {
	email, ok := service.NormalizeEmail(text)
	if !ok {
		return "", invalidEmail()
	}

	return email, nil
}

func invalidEmail() *refusal { return valueError("Email must be a valid email address.") }

// emailField takes an email. Python's EmailStr refuses half a character as any other address it does not take.
func emailField(value any) (any, *refusal) {
	if text, isText := value.(jsonText); isText && hasHalfCharacter(text) {
		return "", invalidEmail()
	}

	return textField(0, 0, emailRule)(value)
}

func passwordRule(text string) (string, *refusal) {
	if !service.IsStrongPassword(text) {
		return "", valueError(
			"Password must be 8-32 characters (at most 72 bytes in UTF-8) and contain at least one " +
				"uppercase letter, one lowercase letter, one digit, and one special character.",
		)
	}

	return text, nil
}

func grantTypeRule(text string) (string, *refusal) {
	if text != "password" {
		return "", &refusal{"string_pattern_mismatch", "String should match pattern '^password$'"}
	}

	return text, nil
}

// tokenName takes the name of a personal token. It is trimmed before its length is checked.
func tokenName(value any) (any, *refusal) {
	text, refused := readText(value)
	if refused != nil {
		return "", refused
	}

	name := strings.TrimFunc(string(text), unicode.IsSpace)

	if refused := checkLength(jsonText(name), 1, 100); refused != nil {
		return "", refused
	}

	if strings.ContainsFunc(name, unicode.IsControl) {
		return "", valueError("Name must not contain control characters.")
	}

	return name, nil
}

// oneOf takes exactly one of these texts. Half a character is refused before the choice, as in Pydantic.
func oneOf(allowed ...string) check {
	return func(value any) (any, *refusal) {
		text, isText := value.(jsonText)
		if isText && hasHalfCharacter(text) {
			_, refused := readText(text)

			return "", refused
		}

		for _, option := range allowed {
			if string(text) == option {
				return option, nil
			}
		}

		return "", &refusal{"enum", "Input should be '" + strings.Join(allowed, "' or '") + "'"}
	}
}

var integerText = regexp.MustCompile(`^([+-]?)([0-9]+(?:_[0-9]+)*)(?:\.0+)?$`)

// integerField takes what Pydantic converts to an integer: a whole float, a boolean and a text too.
func integerField(least, most int64) check {
	return func(value any) (any, *refusal) {
		number, refused := readInteger(value)

		switch {
		case refused != nil:
			return nil, refused
		case number.Cmp(big.NewInt(most)) > 0:
			return nil, &refusal{"less_than_equal", fmt.Sprintf("Input should be less than or equal to %d", most)}
		case number.Cmp(big.NewInt(least)) < 0:
			return nil, &refusal{
				"greater_than_equal", fmt.Sprintf("Input should be greater than or equal to %d", least),
			}
		}

		return int(number.Int64()), nil
	}
}

func readInteger(value any) (*big.Int, *refusal) {
	switch value := value.(type) {
	case bool:
		if value {
			return big.NewInt(1), nil
		}

		return big.NewInt(0), nil
	case jsonNumber:
		if value.integer != nil {
			return value.integer, nil
		}

		return readWholeFloat(value.float)
	case jsonText:
		return readIntegerText(value)
	default:
		return nil, &refusal{"int_type", "Input should be a valid integer"}
	}
}

func tooManyDigits() *refusal {
	return &refusal{"int_parsing_size", "Unable to parse input string as an integer, exceeded maximum size"}
}

func readWholeFloat(float float64) (*big.Int, *refusal) {
	switch {
	case math.IsNaN(float) || math.IsInf(float, 0):
		return nil, &refusal{"finite_number", "Input should be a finite number"}
	case float != math.Trunc(float):
		return nil, &refusal{
			"int_from_float", "Input should be a valid integer, got a number with a fractional part",
		}
	case float >= 1<<63 || float <= -(1<<63):
		return nil, tooManyDigits()
	default:
		return big.NewInt(int64(float)), nil
	}
}

func readIntegerText(value jsonText) (*big.Int, *refusal) {
	text, refused := readText(value)

	switch {
	case refused != nil:
		return nil, refused
	case len(text) > maxJSONDigits:
		return nil, tooManyDigits()
	}

	parts := integerText.FindStringSubmatch(strings.TrimFunc(string(text), unicode.IsSpace))
	if parts == nil {
		return nil, &refusal{
			"int_parsing", "Input should be a valid integer, unable to parse string as an integer",
		}
	}

	number, _ := new(big.Int).SetString(parts[1]+strings.ReplaceAll(parts[2], "_", ""), 10)

	return number, nil
}

// booleanField takes the words that Pydantic takes. Only a query has one.
func booleanField(value any) (any, *refusal) {
	text, _ := value.(jsonText)

	switch strings.ToLower(string(text)) {
	case "true", "1", "yes", "y", "on", "t":
		return true, nil
	case "false", "0", "no", "n", "off", "f":
		return false, nil
	default:
		return nil, &refusal{"bool_parsing", "Input should be a valid boolean, unable to interpret input"}
	}
}

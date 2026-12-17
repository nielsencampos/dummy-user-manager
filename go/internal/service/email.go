package service

import (
	"regexp"
	"slices"
	"strings"
	"unicode"
	"unicode/utf8"

	"golang.org/x/net/idna"
	"golang.org/x/text/cases"
	"golang.org/x/text/language"
	"golang.org/x/text/unicode/norm"
)

// The rules here are those of Python's email-validator, through Pydantic, so that both APIs accept the same
// addresses and store them in the same form. The cases in api/cases/emails.json prove the edges, and the two
// were compared once on every character of Unicode.

const (
	maxEmailInput  = 2048 // characters, before anything is read
	maxEmailBytes  = 254
	maxDomainBytes = 253
	maxLabelBytes  = 63

	// What the part before the @ may have: RFC 5322's "atext", and anything outside ASCII.
	atext = "a-zA-Z0-9_!#$%&'*+\\-/=?^`{|}~\u0080-\U0010FFFF"
	// Python's \w with the other characters of a display name, and Python's \s.
	nameCharacter = `[\p{L}\p{N}_.!#$%&'*+\-/=?^` + "`" + `{|}~]`
	space         = `[\t-\r\x1c-\x20\x{85}\p{Z}]`
)

var (
	// displayName is `Name <address>` or `"Name" <address>`.
	displayName = regexp.MustCompile(
		`^` + space + `*(?:(?:` + nameCharacter + `+` + space + `+)*` + nameCharacter + `+|"(?s:.)+")?` +
			space + `*<(.+)>` + space + `*$`,
	)
	localPart  = regexp.MustCompile(`^[` + atext + `]+(\.[` + atext + `]+)*$`)
	domainText = regexp.MustCompile("^[a-zA-Z0-9.\\-\u0080-\U0010FFFF]+$")
	hostName   = regexp.MustCompile(
		`^[a-zA-Z0-9]([a-zA-Z0-9-]*[a-zA-Z0-9])?(\.[a-zA-Z0-9]([a-zA-Z0-9-]*[a-zA-Z0-9])?)*$`,
	)

	// Domains that never get email (RFC 6761 and others).
	reservedDomains = []string{"arpa", "invalid", "local", "localhost", "onion", "test"}

	domainProfile = idna.New(
		idna.MapForLookup(), idna.Transitional(false), idna.StrictDomainName(false), idna.BidiRule(),
		idna.CheckJoiners(true), idna.ValidateLabels(true), idna.CheckHyphens(false),
	)
)

// lowerEmail puts a whole text in lowercase as Python's str.lower does: a final Greek sigma has its own
// form, and a capital İ becomes two characters. strings.ToLower does neither. A Caser keeps state, so each
// call has its own.
func lowerEmail(text string) string {
	return cases.Lower(language.Und, cases.HandleFinalSigma(true)).String(text)
}

// typedEmail is an email as someone typed it at login, trimmed and in lowercase.
func typedEmail(email string) string { return lowerEmail(strings.TrimFunc(email, isSpace)) }

// NormalizeEmail gives the form in which an address is stored, and tells whether it is valid. The accents
// are composed (NFC), an `xn--` domain becomes the letters it stands for, and all of it is in lowercase.
func NormalizeEmail(email string) (string, bool) {
	if utf8.RuneCountInString(email) > maxEmailInput || strings.ContainsAny(email, "\r\n") {
		return "", false
	}

	if parts := displayName.FindStringSubmatch(email); parts != nil {
		email = parts[1]
	}

	email = strings.TrimFunc(email, isSpace)
	local, domain, hasAt := strings.Cut(email, "@")

	if !hasAt || !isLocalPart(local) {
		return "", false
	}

	// Composing may bring a character that is not allowed, so the check runs again.
	if local = norm.NFC.String(local); !isLocalPart(local) {
		return "", false
	}

	letters, ascii, ok := normalizeDomain(domain)

	if !ok || len(email) > maxEmailBytes ||
		len(local)+len("@")+len(letters) > maxEmailBytes || len(local)+len("@")+len(ascii) > maxEmailBytes {
		return "", false
	}

	return lowerEmail(local + "@" + letters), true
}

func isLocalPart(local string) bool { return localPart.MatchString(local) && isPrintable(local) }

// isPrintable refuses what nobody can see or that sticks to its neighbor: controls, spaces, characters
// that were never assigned, and an accent with no letter before it.
func isPrintable(text string) bool {
	for i, r := range text {
		isAccent := unicode.Is(unicode.M, r) && i > 0

		if !isAccent && !unicode.In(r, unicode.L, unicode.N, unicode.P, unicode.S) {
			return false
		}
	}

	return true
}

// normalizeDomain gives a domain in its letters and in ASCII (`xn--`).
func normalizeDomain(domain string) (letters, ascii string, ok bool) {
	if !domainText.MatchString(domain) || !isPrintable(domain) || hasHiddenDomainCharacter(domain) ||
		hasFakePrefix(domain) {
		return "", "", false
	}

	letters, err := domainProfile.ToUnicode(domain)
	if err != nil {
		return "", "", false
	}

	for label := range strings.SplitSeq(letters, ".") {
		if !isIDNA2008([]rune(label)) || strings.HasPrefix(label, "-") || strings.HasSuffix(label, "-") {
			return "", "", false
		}
	}

	ascii, err = domainProfile.ToASCII(letters)
	if err != nil || !isDeliverable(ascii) || !isPrintable(letters) {
		return "", "", false
	}

	return letters, ascii, true
}

// hasHiddenDomainCharacter finds the characters that the mapping would drop, and those that it would turn
// into a dot, except for the full-width one.
func hasHiddenDomainCharacter(domain string) bool {
	return strings.ContainsFunc(domain, func(r rune) bool {
		isDropped := r == 0xAD || r >= 0x200B && r <= 0x200D
		isDot := r >= utf8.RuneSelf && r != 0xFF0E && strings.Contains(norm.NFKD.String(string(r)), ".")

		return isDropped || isDot
	})
}

// hasFakePrefix finds a label such as `ab--c`: only `xn--` may have two hyphens there.
func hasFakePrefix(domain string) bool {
	for label := range strings.SplitSeq(strings.ToLower(norm.NFKC.String(domain)), ".") {
		characters := []rune(label)

		if len(characters) >= 4 && string(characters[2:4]) == "--" && !strings.HasPrefix(label, "xn") {
			return true
		}
	}

	return false
}

// isDeliverable checks an ASCII domain: its form, its sizes, a dot, a letter at the end and not one of the
// reserved ones.
func isDeliverable(domain string) bool {
	if !hostName.MatchString(domain) || len(domain) > maxDomainBytes || !strings.Contains(domain, ".") {
		return false
	}

	for label := range strings.SplitSeq(domain, ".") {
		if len(label) > maxLabelBytes {
			return false
		}
	}

	if last := domain[len(domain)-1]; last < 'a' || last > 'z' {
		return false
	}

	return !slices.ContainsFunc(reservedDomains, func(reserved string) bool {
		return domain == reserved || strings.HasSuffix(domain, "."+reserved)
	})
}

// isIDNA2008 tells whether a label has only what IDNA 2008 (RFC 5892) allows. The idna package checks
// UTS 46 only, which also takes symbols and emoji.
func isIDNA2008(label []rune) bool {
	var hasArabicDigit, hasPersianDigit bool

	for i, r := range label {
		var before, after rune

		if i > 0 {
			before = label[i-1]
		}

		if i+1 < len(label) {
			after = label[i+1]
		}

		allowed, isSpecial := contextRule(label, r, before, after)

		if !isSpecial {
			allowed = isIDNALetter(r)
		}

		if !allowed {
			return false
		}

		hasArabicDigit = hasArabicDigit || r >= 0x660 && r <= 0x669
		hasPersianDigit = hasPersianDigit || r >= 0x6F0 && r <= 0x6F9
	}

	return !hasArabicDigit || !hasPersianDigit // never both in one label
}

// contextRule has the characters that are allowed only next to others (RFC 5892, appendix A).
func contextRule(label []rune, r, before, after rune) (allowed, isSpecial bool) {
	switch r {
	case 0xB7: // the dot of the Catalan "l·l"
		return before == 'l' && after == 'l', true
	case 0x375: // the Greek numeral sign
		return unicode.Is(unicode.Greek, after), true
	case 0x5F3, 0x5F4: // the Hebrew geresh and gershayim
		return unicode.Is(unicode.Hebrew, before), true
	case 0x30FB: // the Japanese middle dot
		return slices.ContainsFunc(label, func(other rune) bool {
			return other != r && unicode.In(other, unicode.Hiragana, unicode.Katakana, unicode.Han)
		}), true
	default:
		return false, false
	}
}

// isIDNALetter tells whether a character is allowed anywhere: letters, accents and digits, less the
// exceptions of RFC 5892, section 2.6, and what it derives from other properties.
func isIDNALetter(r rune) bool {
	switch {
	case r < utf8.RuneSelf: // the domain was already checked for these
		return true
	case r >= 0x13A0 && r <= 0x13F5: // Cherokee: the capitals are the valid ones
		return true
	case slices.Contains([]rune{0x200C, 0x200D, 0x6FD, 0x6FE, 0xF0B, 0x3007}, r):
		return true
	case slices.Contains([]rune{0x34F, 0x640, 0x7FA, 0x302E, 0x302F, 0x303B}, r), r >= 0x3031 && r <= 0x3035:
		return false
	case r >= 0x1100 && r <= 0x11FF, r >= 0xA960 && r <= 0xA97F, r >= 0xD7B0 && r <= 0xD7FF: // old Hangul
		return false
	case r >= 0x20D0 && r <= 0x20FF, r >= 0x1D100 && r <= 0x1D24F: // accents of symbols and of music
		return false
	case unicode.In(
		r, unicode.Noncharacter_Code_Point, unicode.Other_Default_Ignorable_Code_Point, unicode.Variation_Selector,
	):
		return false
	default:
		return unicode.In(r, unicode.Ll, unicode.Lo, unicode.Lm, unicode.Mn, unicode.Mc, unicode.Nd)
	}
}

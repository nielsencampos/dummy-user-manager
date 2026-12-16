package service

import (
	"strings"
	"testing"

	"github.com/stretchr/testify/assert"
)

// The rules of IDNA 2008 that the cases of the contract do not reach. What is expected is what the Python API
// answers; an empty text is an address that it refuses.
func TestNormalizeEmail(t *testing.T) {
	for email, expected := range map[string]string{
		"a@col\u00b7lecci\u00f3.cat":            "a@col\u00b7lecci\u00f3.cat",
		"a@l\u00b7l.cat":                        "a@l\u00b7l.cat",
		"a@a\u00b7b.cat":                        "",
		"a@\u0375\u03b1.gr":                     "a@\u0375\u03b1.gr",
		"a@\u0375a.gr":                          "",
		"a@\u05d0\u05f3.com":                    "a@\u05d0\u05f3.com",
		"a@a\u05f3.com":                         "",
		"a@\u30a2\u30fb\u30a4.com":              "a@\u30a2\u30fb\u30a4.com",
		"a@a\u30fbb.com":                        "",
		"a@\u0660\u0661.com":                    "",
		"a@\u0660\u06f1.com":                    "",
		"a@\u06f0\u06f1.com":                    "a@\u06f0\u06f1.com",
		"a@\u13a0\u13a1.com":                    "a@\uab70\uab71.com",
		"a@\uab70.com":                          "a@\uab70.com",
		"a@a\u200cb.com":                        "",
		"a@\u0928\u0940\u200c\u0915.com":        "",
		"a@\u0640a.com":                         "",
		"a@\u3031.com":                          "",
		"a@\u1100.com":                          "",
		"a@a\u20d0.com":                         "",
		"a@\u2603.com":                          "",
		"a@\U0001f986.com":                      "",
		"a@a\u00adb.com":                        "",
		"a@a\u3002com":                          "a@a.com",
		"a@a\uff0ecom":                          "a@a.com",
		"a@ab--c.com":                           "",
		"a@xn--bcher-kva.com":                   "a@b\u00fccher.com",
		"a@xn--a.com":                           "",
		"a@-a.com":                              "",
		"a@a-.com":                              "",
		"a@" + strings.Repeat("a", 63) + ".com": "a@" + strings.Repeat("a", 63) + ".com",
		"a@" + strings.Repeat("a", 64) + ".com": "",
		"a@a.c0":                                "",
		"a@example.test":                        "",
		"a@localhost":                           "",
		"a@a..com":                              "",
		"a@com":                                 "",
		"\u0301a@b.com":                         "",
		"\u039f\u0394\u039f\u03a3@b.com":        "\u03bf\u03b4\u03bf\u03c2@b.com",
		"\u0130@b.com":                          "i\u0307@b.com",
		"a\u0000@b.com":                         "",
		"\"A B\" <a@b.com>":                     "a@b.com",
		"A <a@b.com":                            "",
		"a b@c.com":                             "",
		"a@b.com\n":                             "",
		strings.Repeat("a", 250) + "@b.com":     "",
		strings.Repeat("x", 2049):               "",
		"a@\u3007.com":                          "a@\u3007.com",
		"a@\u0f8b.com":                          "a@\u0f8b.com",
		"a@a\u034fb.com":                        "a@ab.com",
		"":                                      "",
		"@":                                     "",
		"a@\u0378.com":                          "",
	} {
		stored, ok := NormalizeEmail(email)

		assert.Equal(t, expected, stored, "%+q", email)
		assert.Equal(t, expected != "", ok, "%+q", email)
	}
}

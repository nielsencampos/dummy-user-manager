package api

import (
	"bytes"
	_ "embed"
	"encoding/json"
	"errors"
	"net/http"
)

// The contract, written by scripts/export_openapi.py, and the pages that show it. The pages load Swagger UI
// and ReDoc from a CDN, by exact version and with the hash of each file.
var (
	//go:embed openapi.json
	contractFile []byte
	//go:embed pages/docs.html
	docsPage []byte
	//go:embed pages/redoc.html
	redocPage []byte
	//go:embed pages/oauth2-redirect.html
	oauth2RedirectPage []byte
)

// versionPlaceholder is the version in the file. Each API puts its own when it serves the contract.
const versionPlaceholder = `"version": "0.0.0"`

// contractOf gives the contract with a version, with no spaces.
func contractOf(version string) ([]byte, error) {
	if bytes.Count(contractFile, []byte(versionPlaceholder)) != 1 {
		return nil, errors.New("openapi.json must have its version placeholder once")
	}

	text, err := json.Marshal(version)
	if err != nil {
		return nil, err
	}

	var compact bytes.Buffer

	full := bytes.Replace(contractFile, []byte(versionPlaceholder), append([]byte(`"version": `), text...), 1)
	if err := json.Compact(&compact, full); err != nil {
		return nil, err
	}

	return compact.Bytes(), nil
}

func (a *api) openAPI(call) (reply, error) { return reply{http.StatusOK, contentJSON, a.contract}, nil }

func page(content []byte) handler {
	return func(call) (reply, error) { return reply{http.StatusOK, contentHTML, content}, nil }
}

# The Go API. The build context is go/, not the project root:
#   docker build -f docker/go.Dockerfile -t dummy-user-manager-go:local go
# The migrations are not here: they run from the Python image (docker/Dockerfile).
#
# The same Go as go/go.mod, pinned by digest. Dependabot updates it, and tests/test_pins.py fails its
# pull request until go.mod says the same.
FROM golang:1.27.5-alpine3.25@sha256:5f45016684b61f62471a0fb44e9f5db16a4583df2cd2897c8e601123415c124d AS build

WORKDIR /src

# Copy dependency files first for layer caching
COPY go.mod go.sum ./
RUN --mount=type=cache,target=/go/pkg/mod go mod download

COPY cmd/ ./cmd/
COPY internal/ ./internal/

# What /openapi.json and the first line of the log say
ARG VERSION=dev

# Static, so that it runs with nothing around it
RUN --mount=type=cache,target=/go/pkg/mod --mount=type=cache,target=/root/.cache/go-build \
    CGO_ENABLED=0 go build -trimpath -ldflags "-s -w -X main.version=${VERSION}" -o /api ./cmd/api

# Nothing else in the image: no shell, no packages. The certificates are for the breached password check.
FROM scratch

COPY --from=build /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/
COPY --from=build /api /api

# The same UID/GID as the Python image. A number: there is no /etc/passwd here.
USER 1000:1000

ENV HOST=0.0.0.0

EXPOSE 8000

ENTRYPOINT ["/api"]

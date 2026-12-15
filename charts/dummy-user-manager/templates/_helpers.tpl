{{/*
The chart's name, or nameOverride.
*/}}
{{- define "dum.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
The release's base name for every object: fullnameOverride, or the release name when it already
contains the chart's name, or <release>-<chart>. With `helm install dummy-user-manager`, the API
is dummy-user-manager and PostgreSQL dummy-user-manager-postgres, as in the old k8s/ manifests.
*/}}
{{- define "dum.fullname" -}}
{{- if .Values.fullnameOverride }}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- $name := default .Chart.Name .Values.nameOverride }}
{{- if contains $name .Release.Name }}
{{- .Release.Name | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- end }}
{{- end }}

{{/*
PostgreSQL's objects (Service, StatefulSet, Secret, NetworkPolicy). The Service name is the host
in DATABASE_URL.
*/}}
{{- define "dum.postgresql.fullname" -}}
{{- printf "%s-postgres" (include "dum.fullname" .) | trunc 63 | trimSuffix "-" }}
{{- end }}

{{- define "dum.chart" -}}
{{- printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Standard labels (https://helm.sh/docs/chart_best_practices/labels/), without the component.
*/}}
{{- define "dum.labels" -}}
helm.sh/chart: {{ include "dum.chart" . }}
app.kubernetes.io/name: {{ include "dum.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
app.kubernetes.io/part-of: {{ include "dum.name" . }}
{{- end }}

{{/*
Selector labels; they never change after the first install (a selector is immutable).
*/}}
{{- define "dum.api.selectorLabels" -}}
app.kubernetes.io/name: {{ include "dum.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/component: api
{{- end }}

{{- define "dum.postgresql.selectorLabels" -}}
app.kubernetes.io/name: {{ include "dum.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/component: database
{{- end }}

{{- define "dum.api.labels" -}}
{{ include "dum.labels" . }}
app.kubernetes.io/component: api
{{- end }}

{{- define "dum.postgresql.labels" -}}
{{ include "dum.labels" . }}
app.kubernetes.io/component: database
{{- end }}

{{/*
The API image: repository (required: no owner is baked into the chart), tag (the chart's
appVersion by default, never `latest`) and, when set, the digest: repository:tag@sha256:...
*/}}
{{- define "dum.image" -}}
{{- $repository := required "image.repository is required, e.g. --set image.repository=ghcr.io/<owner>/dummy-user-manager" .Values.image.repository }}
{{- $tag := default .Chart.AppVersion .Values.image.tag | toString }}
{{- if eq $tag "latest" }}
{{- fail "image.tag must be an exact version, never latest" }}
{{- end }}
{{- if .Values.image.digest }}
{{- printf "%s:%s@%s" $repository $tag .Values.image.digest }}
{{- else }}
{{- printf "%s:%s" $repository $tag }}
{{- end }}
{{- end }}

{{- define "dum.postgresql.image" -}}
{{- with .Values.postgresql.image }}
{{- if .digest }}
{{- printf "%s:%s@%s" .repository (toString .tag) .digest }}
{{- else }}
{{- printf "%s:%s" .repository (toString .tag) }}
{{- end }}
{{- end }}
{{- end }}

{{- define "dum.localDatabase" -}}
{{- if eq .Values.database.mode "local" }}true{{ end }}
{{- end }}

{{/*
The API's Secret: an existing one (auth.existingSecret) or the chart's own.
*/}}
{{- define "dum.secretName" -}}
{{- default (include "dum.fullname" .) .Values.auth.existingSecret }}
{{- end }}

{{/*
PostgreSQL's password Secret (local mode): an existing one or the chart's own.
*/}}
{{- define "dum.postgresql.secretName" -}}
{{- default (include "dum.postgresql.fullname" .) .Values.postgresql.auth.existingSecret }}
{{- end }}

{{/*
Whether the API's NetworkPolicy has the HTTPS (443) egress rule: on, and the check not off.
*/}}
{{- define "dum.httpsEgress" -}}
{{- if and .Values.networkPolicy.allowHttpsEgress (ne (lower (toString .Values.config.BREACHED_PASSWORD_CHECK)) "off") }}true{{ end }}
{{- end }}

{{- define "dum.databaseCaDir" -}}
/etc/dummy-user-manager/database-ca
{{- end }}

{{/*
The database environment of the API and of the migrate init container.

local:    POSTGRES_PASSWORD from PostgreSQL's Secret, and DATABASE_URL built from it by Kubernetes
          ($(POSTGRES_PASSWORD) expands an earlier variable), so the password is written once.
external: DATABASE_URL from externalDatabase.existingSecret (required); with a CA
          (externalDatabase.tls.existingSecret), libpq's PGSSLMODE=verify-full and PGSSLROOTCERT.
*/}}
{{- define "dum.databaseEnv" -}}
{{- if include "dum.localDatabase" . }}
- name: POSTGRES_PASSWORD
  valueFrom:
    secretKeyRef:
      name: {{ include "dum.postgresql.secretName" . }}
      key: {{ .Values.postgresql.auth.existingSecretKey }}
- name: DATABASE_URL
  value: {{ printf "postgresql://%s:$(POSTGRES_PASSWORD)@%s:5432/%s" .Values.postgresql.auth.username (include "dum.postgresql.fullname" .) .Values.postgresql.auth.database | quote }}
{{- else }}
- name: DATABASE_URL
  valueFrom:
    secretKeyRef:
      name: {{ required "database.mode=external needs externalDatabase.existingSecret: a Secret with the database URL (never the URL itself in values)" .Values.externalDatabase.existingSecret }}
      key: {{ .Values.externalDatabase.existingSecretKey }}
{{- if .Values.externalDatabase.tls.existingSecret }}
- name: PGSSLMODE
  value: verify-full
- name: PGSSLROOTCERT
  value: {{ printf "%s/%s" (include "dum.databaseCaDir" .) .Values.externalDatabase.tls.caKey | quote }}
{{- end }}
{{- end }}
{{- end }}

{{- define "dum.databaseCaMount" -}}
{{- if and (not (include "dum.localDatabase" .)) .Values.externalDatabase.tls.existingSecret }}
- name: database-ca
  mountPath: {{ include "dum.databaseCaDir" . }}
  readOnly: true
{{- end }}
{{- end }}

{{/*
The container securityContext of the Pod Security "restricted" profile.
*/}}
{{- define "dum.containerSecurityContext" -}}
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
capabilities:
  drop: ["ALL"]
{{- end }}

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

Every object asks for it, so it is also where values from an older chart stop.
*/}}
{{- define "dum.fullname" -}}
{{- if not (and .Values.api .Values.copyFrom .Values.mcp .Values.serviceAccount) }}
{{- fail "these are the values of an older chart, without the new ones: use --reset-then-reuse-values instead of --reuse-values" }}
{{- end }}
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
The objects of each part. The Service of a database is the host in DATABASE_URL.
*/}}
{{- define "dum.postgresql.fullname" -}}
{{- printf "%s-postgres" (include "dum.fullname" .) | trunc 63 | trimSuffix "-" }}
{{- end }}

{{- define "dum.mysql.fullname" -}}
{{- printf "%s-mysql" (include "dum.fullname" .) | trunc 63 | trimSuffix "-" }}
{{- end }}

{{- define "dum.mcp.fullname" -}}
{{- printf "%s-mcp" (include "dum.fullname" .) | trunc 63 | trimSuffix "-" }}
{{- end }}

{{- define "dum.chart" -}}
{{- printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Selector labels, without the component; they never change after the first install (a selector is
immutable). The components: `api`, `database` (PostgreSQL, whose label is from when it was the only
one), `mysql`, `mcp` and `copy`.
*/}}
{{- define "dum.selectorLabels" -}}
app.kubernetes.io/name: {{ include "dum.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{/*
Standard labels (https://helm.sh/docs/chart_best_practices/labels/), without the component.
*/}}
{{- define "dum.labels" -}}
helm.sh/chart: {{ include "dum.chart" . }}
{{ include "dum.selectorLabels" . }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
app.kubernetes.io/part-of: {{ include "dum.name" . }}
{{- end }}

{{- define "dum.api.selectorLabels" -}}
{{ include "dum.selectorLabels" . }}
app.kubernetes.io/component: api
{{- end }}

{{- define "dum.api.labels" -}}
{{ include "dum.labels" . }}
app.kubernetes.io/component: api
{{- end }}

{{- define "dum.postgresql.selectorLabels" -}}
{{ include "dum.selectorLabels" . }}
app.kubernetes.io/component: database
{{- end }}

{{- define "dum.postgresql.labels" -}}
{{ include "dum.labels" . }}
app.kubernetes.io/component: database
{{- end }}

{{- define "dum.mysql.selectorLabels" -}}
{{ include "dum.selectorLabels" . }}
app.kubernetes.io/component: mysql
{{- end }}

{{- define "dum.mysql.labels" -}}
{{ include "dum.labels" . }}
app.kubernetes.io/component: mysql
{{- end }}

{{- define "dum.mcp.selectorLabels" -}}
{{ include "dum.selectorLabels" . }}
app.kubernetes.io/component: mcp
{{- end }}

{{- define "dum.mcp.labels" -}}
{{ include "dum.labels" . }}
app.kubernetes.io/component: mcp
{{- end }}

{{- define "dum.copy.selectorLabels" -}}
{{ include "dum.selectorLabels" . }}
app.kubernetes.io/component: copy
{{- end }}

{{- define "dum.copy.labels" -}}
{{ include "dum.labels" . }}
app.kubernetes.io/component: copy
{{- end }}

{{/*
An image of this project, from (dict "root" . "image" <values> "suffix" "-go"): repository:tag, with
@digest when there is one. What <values> leaves empty comes from `image`: the repository with the
suffix, and the tag. The repository is required (no owner is baked into the chart), and the tag is
the chart's appVersion by default, never `latest`.
*/}}
{{- define "dum.imageOf" -}}
{{- $main := .root.Values.image }}
{{- $repository := .image.repository }}
{{- if not $repository }}
{{- $repository = printf "%s%s" (required "image.repository is required, e.g. --set image.repository=ghcr.io/<owner>/dummy-user-manager" $main.repository) .suffix }}
{{- end }}
{{- $tag := coalesce .image.tag $main.tag .root.Chart.AppVersion | toString }}
{{- if eq $tag "latest" }}
{{- fail "the tag of an image must be an exact version, never latest" }}
{{- end }}
{{- printf "%s:%s" $repository $tag }}
{{- with .image.digest }}@{{ . }}{{ end }}
{{- end }}

{{/*
The Python image: the Python API, and the migrations of either API.
*/}}
{{- define "dum.image" -}}
{{- include "dum.imageOf" (dict "root" . "image" .Values.image "suffix" "") }}
{{- end }}

{{- define "dum.api.image" -}}
{{- if eq .Values.api.implementation "go" }}
{{- include "dum.imageOf" (dict "root" . "image" .Values.api.goImage "suffix" "-go") }}
{{- else }}
{{- include "dum.image" . }}
{{- end }}
{{- end }}

{{- define "dum.mcp.image" -}}
{{- include "dum.imageOf" (dict "root" . "image" .Values.mcp.image "suffix" "-mcp") }}
{{- end }}

{{/*
A database's image, from its `image` values.
*/}}
{{- define "dum.databaseImage" -}}
{{- printf "%s:%s" .repository (toString .tag) }}
{{- with .digest }}@{{ . }}{{ end }}
{{- end }}

{{/*
Secrets: an existing one, or the chart's own.
*/}}
{{- define "dum.secretName" -}}
{{- default (include "dum.fullname" .) .Values.auth.existingSecret }}
{{- end }}

{{- define "dum.postgresql.secretName" -}}
{{- default (include "dum.postgresql.fullname" .) .Values.postgresql.auth.existingSecret }}
{{- end }}

{{- define "dum.mysql.secretName" -}}
{{- default (include "dum.mysql.fullname" .) .Values.mysql.auth.existingSecret }}
{{- end }}

{{- define "dum.mcp.secretName" -}}
{{- default (include "dum.mcp.fullname" .) .Values.mcp.existingSecret }}
{{- end }}

{{/*
A key of one of the chart's own Secrets, in base64, from (dict "root" . "name" <Secret> "key" <key>
"length" 32): what the Secret already has, read with `lookup`, or random letters and digits. So it
is generated once and never changes. `lookup` returns nothing under `helm template` and Argo CD,
where every render would have another one: use an existing Secret there.
*/}}
{{- define "dum.generatedOnce" -}}
{{- $existing := lookup "v1" "Secret" .root.Release.Namespace .name }}
{{- if and $existing $existing.data (hasKey $existing.data .key) }}
{{- index $existing.data .key }}
{{- else }}
{{- randAlphaNum .length | b64enc }}
{{- end }}
{{- end }}

{{/*
The database the API uses, and the one copyFrom copies from (always of the other engine), described
in the same way, as YAML, for the helpers below:
  engine, local (whether the chart runs it), values (externalDatabase or copyFrom), url (the
  variable with its URL) and volume (the one with its CA).
*/}}
{{- define "dum.database" -}}
engine: {{ .Values.database.engine }}
local: {{ eq .Values.database.mode "local" }}
values: {{ toJson .Values.externalDatabase }}
key: externalDatabase
url: DATABASE_URL
volume: database-ca
{{- end }}

{{- define "dum.sourceDatabase" -}}
engine: {{ eq .Values.database.engine "mysql" | ternary "postgresql" "mysql" }}
local: {{ eq .Values.copyFrom.mode "local" }}
values: {{ toJson .Values.copyFrom }}
key: copyFrom
url: SOURCE_DATABASE_URL
volume: source-database-ca
{{- end }}

{{/*
Whether the chart runs an engine in the cluster, from (list . "mysql"): as the API's database, or as
the one copyFrom copies from. Nil-safe, since it is asked before dum.fullname.
*/}}
{{- define "dum.runs" -}}
{{- $root := index . 0 }}
{{- $used := eq ($root.Values.database.engine | default "postgresql") (index . 1) }}
{{- $mode := $used | ternary $root.Values.database.mode (($root.Values.copyFrom).mode) }}
{{- if eq ($mode | default "") "local" }}true{{ end }}
{{- end }}

{{- define "dum.databaseCaDir" -}}
/etc/dummy-user-manager/{{ . }}
{{- end }}

{{/*
A database's port: the engine's own, or the external one's when it says another.
*/}}
{{- define "dum.databasePort" -}}
{{- $default := eq .engine "mysql" | ternary 3306 5432 }}
{{- if .local }}{{ $default }}{{ else }}{{ .values.port | default $default | int }}{{ end }}
{{- end }}

{{/*
The environment that leads to a database, from (dict "root" . "db" <dum.database>).

local:    its password from the database's Secret, and the URL built from it by Kubernetes
          ($(POSTGRES_PASSWORD) expands an earlier variable), so the password is written once.
external: the URL from existingSecret; with a CA (tls.existingSecret), what makes each driver check
          the server's certificate and name.
*/}}
{{- define "dum.databaseEnv" -}}
{{- $mysql := eq .db.engine "mysql" }}
{{- if .db.local }}
{{- $password := $mysql | ternary "MYSQL_PASSWORD" "POSTGRES_PASSWORD" }}
{{- $auth := $mysql | ternary .root.Values.mysql.auth .root.Values.postgresql.auth }}
{{- $host := include (printf "dum.%s.fullname" .db.engine) .root }}
- name: {{ $password }}
  valueFrom:
    secretKeyRef:
      name: {{ include (printf "dum.%s.secretName" .db.engine) .root }}
      key: {{ $auth.existingSecretKey }}
- name: {{ .db.url }}
  value: {{ printf "%s://%s:$(%s)@%s:%s/%s" .db.engine $auth.username $password $host (include "dum.databasePort" .db) $auth.database | quote }}
{{- else }}
- name: {{ .db.url }}
  valueFrom:
    secretKeyRef:
      name: {{ required (printf "an external database needs %s.existingSecret: a Secret with its URL (never the URL itself in values)" .db.key) .db.values.existingSecret }}
      key: {{ .db.values.existingSecretKey }}
{{- with .db.values.tls.existingSecret }}
{{- $ca := printf "%s/%s" (include "dum.databaseCaDir" $.db.volume) $.db.values.tls.caKey | quote }}
{{- if $mysql }}
- name: MYSQL_SSL_CA
  value: {{ $ca }}
{{- else }}
- name: PGSSLMODE
  value: verify-full
- name: PGSSLROOTCERT
  value: {{ $ca }}
{{- end }}
{{- end }}
{{- end }}
{{- end }}

{{/*
The volume with a database's CA and its mount, both empty without one, from a dum.database.
*/}}
{{- define "dum.databaseCaVolume" -}}
{{- if and (not .local) .values.tls.existingSecret }}
- name: {{ .volume }}
  secret:
    secretName: {{ .values.tls.existingSecret }}
    items:
      - key: {{ .values.tls.caKey }}
        path: {{ .values.tls.caKey }}
{{- end }}
{{- end }}

{{- define "dum.databaseCaMount" -}}
{{- if and (not .local) .values.tls.existingSecret }}
- name: {{ .volume }}
  mountPath: {{ include "dum.databaseCaDir" .volume }}
  readOnly: true
{{- end }}
{{- end }}

{{/*
Egress rules. To a database, from (dict "root" . "db" <dum.database>): the pod of this release, or
the external addresses, always on its port only.
*/}}
{{- define "dum.databaseEgress" -}}
- to:
    {{- if .db.local }}
    - podSelector:
        matchLabels:
          {{- include (printf "dum.%s.selectorLabels" .db.engine) .root | nindent 10 }}
    {{- else }}
    {{- if empty .db.values.cidrs }}
    {{- fail (printf "an external database with networkPolicy.enabled needs %s.cidrs: its addresses, e.g. [\"10.20.0.5/32\"]" .db.key) }}
    {{- end }}
    {{- range .db.values.cidrs }}
    - ipBlock:
        cidr: {{ . | quote }}
    {{- end }}
    {{- end }}
  ports:
    - protocol: TCP
      port: {{ include "dum.databasePort" .db }}
{{- end }}

{{/*
Which nodes may run the pods of this project: the API, the MCP server and the copy.
*/}}
{{- define "dum.placement" -}}
{{- with .Values.nodeSelector }}
nodeSelector:
  {{- toYaml . | nindent 2 }}
{{- end }}
{{- with .Values.tolerations }}
tolerations:
  {{- toYaml . | nindent 2 }}
{{- end }}
{{- end }}

{{/*
To DNS, only to the cluster's DNS pods.
*/}}
{{- define "dum.dnsEgress" -}}
- to:
    - namespaceSelector:
        matchLabels:
          kubernetes.io/metadata.name: {{ .Values.networkPolicy.dns.namespace }}
      podSelector:
        matchLabels:
          {{- toYaml .Values.networkPolicy.dns.podLabels | nindent 10 }}
  ports:
    - protocol: UDP
      port: 53
    - protocol: TCP
      port: 53
{{- end }}

{{/*
Who may reach a database of this release: the API's pods and, during a copy, the copy's.
*/}}
{{- define "dum.databaseClients" -}}
- podSelector:
    matchLabels:
      {{- include "dum.api.selectorLabels" . | nindent 6 }}
{{- if .Values.copyFrom.mode }}
- podSelector:
    matchLabels:
      {{- include "dum.copy.selectorLabels" . | nindent 6 }}
{{- end }}
{{- end }}

{{/*
Whether the API's NetworkPolicy has the HTTPS (443) egress rule: on, and the check not off.
*/}}
{{- define "dum.httpsEgress" -}}
{{- if and .Values.networkPolicy.allowHttpsEgress (ne (lower (toString .Values.config.BREACHED_PASSWORD_CHECK)) "off") }}true{{ end }}
{{- end }}

{{/*
What every pod has, from (dict "root" . "user" 1000): no token of the Kubernetes API, which nothing
here calls, the service account when one was chosen, and what the Pod Security "restricted" profile
asks of a pod. fsGroup gives the volumes to the user.
*/}}
{{- define "dum.podSecurity" -}}
{{- $account := .root.Values.serviceAccount -}}
automountServiceAccountToken: false
{{- if or $account.create $account.name }}
serviceAccountName: {{ default (include "dum.fullname" .root) $account.name }}
{{- end }}
securityContext:
  runAsNonRoot: true
  runAsUser: {{ .user }}
  runAsGroup: {{ .user }}
  fsGroup: {{ .user }}
  seccompProfile:
    type: RuntimeDefault
{{- end }}

{{/*
Keeps a pod that has to go listening for a moment more: the Service still sends it requests until
every node hears that it is leaving, and they would be refused. The sleep is Kubernetes' own, since
the Go image has no shell (1.30 or later; 1.29 ignores it).
*/}}
{{- define "dum.leaveSlowly" -}}
preStop:
  sleep:
    seconds: 5
{{- end }}

{{/*
What the "restricted" profile asks of a container, and a read-only root filesystem.
*/}}
{{- define "dum.containerSecurityContext" -}}
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
capabilities:
  drop: ["ALL"]
{{- end }}

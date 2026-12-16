# Installs the Helm chart in charts/dummy-user-manager (the single source of truth for Kubernetes)
# on the throwaway kind cluster of ../cluster, with what a local test needs and nothing else:
#
# - the namespace, labeled to enforce the Pod Security "restricted" profile (a chart does not own
#   its namespace);
# - the API's Secret: a generated test JWT_SECRET_KEY and a test admin with a generated password,
#   created on startup (auth.existingSecret);
# - database_mode = "local": a Secret with a generated password (postgresql.auth.existingSecret or
#   mysql.auth.existingSecret), and the chart's StatefulSet of database_engine;
#   database_mode = "external": a Secret with external_database_url and, for TLS, one with
#   external_database_ca (externalDatabase), and the egress opened to external_database_cidrs only;
# - the locally built images (var.image and, for the Go API and the MCP server, the same name and tag
#   with -go and -mcp), loaded into the node and never pulled.
#
# The secrets are made here rather than by the chart's lookup, so Terraform knows them (the admin
# password is an output) and they never change between applies.

locals {
  chart_path = var.chart_path != "" ? var.chart_path : abspath("${path.module}/../../../charts/dummy-user-manager")

  # dummy-user-manager:local -> repository dummy-user-manager, tag local (a registry port such as
  # localhost:5000/app:tag keeps its colon in the repository).
  image_repository = regex("^(.+):([^:/]+)$", var.image)[0]
  image_tag        = regex("^(.+):([^:/]+)$", var.image)[1]

  api_secret      = "${var.release_name}-test"
  password_secret = "${var.release_name}-database-test"
  database_secret = "${var.release_name}-database"
  ca_secret       = "${var.release_name}-database-ca"
  ca_secrets      = var.database_mode == "external" && var.external_database_ca != "" ? [local.ca_secret] : []

  values = {
    image = {
      repository = local.image_repository
      tag        = local.image_tag
      pullPolicy = "Never"
    }
    auth     = { existingSecret = local.api_secret }
    api      = { implementation = var.api_implementation }
    database = { mode = var.database_mode, engine = var.database_engine }
    mcp      = { enabled = var.mcp_enabled }
  }

  # Each mode's values, encoded apart (the two objects have different shapes).
  database_values = var.database_mode == "local" ? yamlencode({
    (var.database_engine) = {
      auth = { existingSecret = local.password_secret, existingSecretKey = "password" }
    }
    }) : yamlencode({
    externalDatabase = {
      existingSecret = local.database_secret
      cidrs          = var.external_database_cidrs
      tls            = { existingSecret = join("", local.ca_secrets) }
    }
  })
}

# A test key, only for this cluster; never a real one.
resource "random_password" "jwt_secret_key" {
  length  = 48
  special = false
}

# Letters and digits only: it goes into DATABASE_URL unencoded.
resource "random_password" "database" {
  length  = 32
  special = false
}

# Passes the API's password rules (8-32 characters, upper, lower, digit, special) and, being random,
# the breached password check that runs on the startup admin.
resource "random_password" "admin" {
  length           = 24
  min_upper        = 2
  min_lower        = 2
  min_numeric      = 2
  min_special      = 2
  override_special = "!#%*-_=+"
}

resource "kubernetes_namespace_v1" "this" {
  metadata {
    name = var.namespace
    labels = {
      # Refuse any pod that breaks the Pod Security "restricted" profile.
      "pod-security.kubernetes.io/enforce" = "restricted"
      "pod-security.kubernetes.io/warn"    = "restricted"
    }
  }
}

# The API reads ADMIN_* on startup and creates this admin when none exists.
resource "kubernetes_secret_v1" "api" {
  metadata {
    name      = local.api_secret
    namespace = kubernetes_namespace_v1.this.metadata[0].name
  }

  data = {
    JWT_SECRET_KEY = random_password.jwt_secret_key.result
    ADMIN_NAME     = var.admin_name
    ADMIN_EMAIL    = var.admin_email
    ADMIN_PASSWORD = random_password.admin.result
  }
}

resource "kubernetes_secret_v1" "password" {
  count = var.database_mode == "local" ? 1 : 0

  metadata {
    name      = local.password_secret
    namespace = kubernetes_namespace_v1.this.metadata[0].name
  }

  data = {
    password = random_password.database.result
  }
}

resource "kubernetes_secret_v1" "database" {
  count = var.database_mode == "external" ? 1 : 0

  metadata {
    name      = local.database_secret
    namespace = kubernetes_namespace_v1.this.metadata[0].name
  }

  data = {
    database-url = var.external_database_url
  }
}

resource "kubernetes_secret_v1" "ca" {
  count = length(local.ca_secrets)

  metadata {
    name      = local.ca_secret
    namespace = kubernetes_namespace_v1.this.metadata[0].name
  }

  data = {
    "ca.crt" = var.external_database_ca
  }
}

resource "helm_release" "this" {
  name      = var.release_name
  namespace = kubernetes_namespace_v1.this.metadata[0].name
  chart     = local.chart_path

  values = [yamlencode(local.values), local.database_values]

  # Waits for the database's StatefulSet and for the API's rollout (its init container migrates).
  wait    = true
  timeout = 300

  depends_on = [
    kubernetes_secret_v1.api, kubernetes_secret_v1.password, kubernetes_secret_v1.database,
    kubernetes_secret_v1.ca,
  ]
}

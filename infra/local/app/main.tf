# Applies the manifests in k8s/ as they are: every *.yaml there is split into documents and decoded
# with yamldecode, so the YAML stays the single source of truth. Only three things change, all for a
# throwaway local cluster:
#
# - the deployment (its migrate init container too) runs the locally built image (var.image),
#   never pulled from a registry;
# - the secrets come from k8s/secret.example.yaml with a generated JWT_SECRET_KEY, a generated
#   PostgreSQL password (in POSTGRES_PASSWORD and DATABASE_URL) and a test admin with a generated
#   password (a real k8s/secret.yaml, ignored by git, is never read);
# - nothing else: the namespace, configmap, PostgreSQL StatefulSet, services and NetworkPolicies
#   are applied unchanged.

locals {
  manifests_dir = var.manifests_dir != "" ? var.manifests_dir : abspath("${path.module}/../../../k8s")

  # secret.example.yaml is a template and secret.yaml holds real secrets: both are handled apart.
  manifest_files = [for f in sort(fileset(local.manifests_dir, "*.yaml")) : f if !startswith(f, "secret")]

  documents = flatten([
    for f in local.manifest_files : [
      for i, body in split("\n---\n", file("${local.manifests_dir}/${f}")) : {
        key  = "${trimsuffix(f, ".yaml")}/${i}"
        body = body
      }
    ]
  ])

  # A document with only comments decodes to null.
  manifests = { for d in local.documents : d.key => yamldecode(d.body) if yamldecode(d.body) != null }

  # A ${VAR}-style placeholder left in a manifest would be applied literally: refuse to plan instead.
  files_with_placeholders = [
    for f in local.manifest_files : f if strcontains(file("${local.manifests_dir}/${f}"), "$${")
  ]

  namespaces = { for k, m in local.manifests : k => m if m.kind == "Namespace" }

  deployments = {
    for k, m in local.manifests : k => merge(m, {
      spec = merge(m.spec, {
        template = merge(m.spec.template, {
          spec = merge(m.spec.template.spec, {
            initContainers = [
              for c in try(m.spec.template.spec.initContainers, []) : merge(c, {
                image           = var.image
                imagePullPolicy = "Never"
              })
            ]
            containers = [
              for c in m.spec.template.spec.containers : merge(c, {
                image           = var.image
                imagePullPolicy = "Never"
              })
            ]
          })
        })
      })
    }) if m.kind == "Deployment"
  }

  # Waited on (rollout) before the deployment, whose init container migrates the database.
  statefulsets = { for k, m in local.manifests : k => m if m.kind == "StatefulSet" }

  others = {
    for k, m in local.manifests : k => m
    if !contains(["Namespace", "Deployment", "StatefulSet"], m.kind)
  }

  # secret.example.yaml holds one Secret per document, keyed here by name.
  secret_examples = {
    for body in split("\n---\n", file("${local.manifests_dir}/secret.example.yaml")) :
    yamldecode(body).metadata.name => yamldecode(body) if yamldecode(body) != null
  }

  # The API reads ADMIN_* on startup and creates this admin when none exists.
  secret_values = {
    dummy-user-manager-secrets = {
      JWT_SECRET_KEY = random_password.jwt_secret_key.result
      DATABASE_URL   = "postgresql://dum:${random_password.postgres.result}@dummy-user-manager-postgres:5432/dummy_user_manager"
      ADMIN_NAME     = var.admin_name
      ADMIN_EMAIL    = var.admin_email
      ADMIN_PASSWORD = random_password.admin.result
    }
    dummy-user-manager-postgres = {
      POSTGRES_PASSWORD = random_password.postgres.result
    }
  }

  # stringData is write-only in the API, so the secrets are applied as base64 data instead.
  secrets = {
    for name, example in local.secret_examples : name => merge(
      { for k, v in example : k => v if k != "stringData" },
      { data = { for k, v in local.secret_values[name] : k => base64encode(v) } },
    )
  }
}

# A test key, only for this cluster; never a real one.
resource "random_password" "jwt_secret_key" {
  length  = 48
  special = false
}

# Letters and digits only: it goes into DATABASE_URL unencoded.
resource "random_password" "postgres" {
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

resource "kubernetes_manifest" "namespace" {
  for_each = local.namespaces

  manifest = each.value

  lifecycle {
    precondition {
      condition     = length(local.files_with_placeholders) == 0
      error_message = "Unresolved $${...} placeholders in: ${join(", ", local.files_with_placeholders)}."
    }
  }
}

resource "kubernetes_manifest" "secret" {
  for_each = local.secrets

  manifest = each.value

  depends_on = [kubernetes_manifest.namespace]
}

resource "kubernetes_manifest" "this" {
  for_each = local.others

  manifest = each.value

  depends_on = [kubernetes_manifest.namespace]
}

resource "kubernetes_manifest" "statefulset" {
  for_each = local.statefulsets

  manifest = each.value

  wait {
    rollout = true
  }

  timeouts {
    create = "5m"
    update = "5m"
  }

  depends_on = [kubernetes_manifest.secret, kubernetes_manifest.this]
}

resource "kubernetes_manifest" "deployment" {
  for_each = local.deployments

  manifest = each.value

  wait {
    rollout = true
  }

  timeouts {
    create = "5m"
    update = "5m"
  }

  depends_on = [kubernetes_manifest.secret, kubernetes_manifest.this, kubernetes_manifest.statefulset]
}

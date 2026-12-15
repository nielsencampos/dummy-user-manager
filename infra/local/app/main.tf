# Applies the manifests in k8s/ as they are: every *.yaml there is split into documents and decoded
# with yamldecode, so the YAML stays the single source of truth. Only three things change, all for a
# throwaway local cluster:
#
# - the deployment runs the locally built image (var.image), never pulled from a registry;
# - the secret comes from k8s/secret.example.yaml with a generated JWT_SECRET_KEY and a test admin
#   with a generated password (a real k8s/secret.yaml, ignored by git, is never read);
# - nothing else: the namespace, configmap, PVCs, service and NetworkPolicy are applied unchanged.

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

  others = { for k, m in local.manifests : k => m if !contains(["Namespace", "Deployment"], m.kind) }

  secret_example = yamldecode(file("${local.manifests_dir}/secret.example.yaml"))

  # The API reads ADMIN_* on startup and creates this admin when none exists.
  secret_values = {
    JWT_SECRET_KEY = random_password.jwt_secret_key.result
    ADMIN_NAME     = var.admin_name
    ADMIN_EMAIL    = var.admin_email
    ADMIN_PASSWORD = random_password.admin.result
  }

  # stringData is write-only in the API, so the secret is applied as base64 data instead.
  secret = merge(
    { for k, v in local.secret_example : k => v if k != "stringData" },
    { data = { for k, v in local.secret_values : k => base64encode(v) } },
  )
}

# A test key, only for this cluster; never a real one.
resource "random_password" "jwt_secret_key" {
  length  = 48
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
  manifest = local.secret

  depends_on = [kubernetes_manifest.namespace]
}

resource "kubernetes_manifest" "this" {
  for_each = local.others

  manifest = each.value

  depends_on = [kubernetes_manifest.namespace]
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

  depends_on = [kubernetes_manifest.secret, kubernetes_manifest.this]
}

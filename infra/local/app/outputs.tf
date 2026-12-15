output "namespace" {
  description = "Namespace of the API."
  value       = one([for m in values(local.namespaces) : m.metadata.name])
  depends_on  = [kubernetes_manifest.namespace]
}

output "admin_email" {
  description = "Email of the test admin."
  value       = var.admin_email
}

output "admin_password" {
  description = "Generated password of the test admin (terraform output -raw admin_password)."
  value       = random_password.admin.result
  sensitive   = true
}

output "applied" {
  description = "Manifests applied from k8s/, as file/document index."
  value = sort(concat(
    keys(local.namespaces), keys(local.others), keys(local.statefulsets), keys(local.deployments),
    [for name in keys(local.secrets) : "secret.example/${name}"],
  ))
}

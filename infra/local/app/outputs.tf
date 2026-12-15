output "namespace" {
  description = "Namespace of the release."
  value       = helm_release.this.namespace
}

output "release_name" {
  description = "Name of the Helm release."
  value       = helm_release.this.name
}

output "database_mode" {
  description = "local or external."
  value       = var.database_mode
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

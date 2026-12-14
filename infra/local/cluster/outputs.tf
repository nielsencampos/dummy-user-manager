output "cluster_name" {
  description = "Name of the kind cluster."
  value       = var.cluster_name
}

output "kubeconfig_path" {
  description = "Absolute path of the cluster's kubeconfig; pass it to the app stack and to kubectl --kubeconfig."
  value       = local.kubeconfig_path
  depends_on  = [terraform_data.cluster]
}

output "context" {
  description = "kubectl context of the cluster inside the kubeconfig."
  value       = local.context
}

output "image" {
  description = "API image loaded into the node (empty when none was)."
  value       = var.image
  depends_on  = [terraform_data.image]
}

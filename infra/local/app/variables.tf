variable "kubeconfig_path" {
  description = "Kubeconfig of the cluster (the kubeconfig_path output of the cluster stack)."
  type        = string
}

variable "context" {
  description = "kubectl context inside the kubeconfig (the context output of the cluster stack)."
  type        = string
  default     = "kind-dummy-user-manager"
}

variable "manifests_dir" {
  description = "Directory with the Kubernetes manifests to apply. Empty means the repository's k8s/, the single source of truth."
  type        = string
  default     = ""
}

variable "image" {
  description = "API image for the deployment, already loaded into the node (the cluster stack's image input). It replaces the release image of k8s/deployment.yaml, and is never pulled."
  type        = string
  default     = "dummy-user-manager:local"
}

variable "admin_name" {
  description = "Name of the test admin the API creates on startup (ADMIN_NAME): first and last name, letters only."
  type        = string
  default     = "Test Admin"
}

variable "admin_email" {
  description = "Email of the test admin the API creates on startup (ADMIN_EMAIL)."
  type        = string
  default     = "admin@example.com"
}

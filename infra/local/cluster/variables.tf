variable "cluster_name" {
  description = "Name of the kind cluster. The kubectl context is kind-<cluster_name>."
  type        = string
  default     = "dummy-user-manager"
}

variable "node_image" {
  description = "kindest/node image for the cluster, ideally pinned by digest. Empty uses the default of the installed kind release, so pinning kind pins Kubernetes too."
  type        = string
  default     = ""
}

variable "kubeconfig_path" {
  description = "Where kind writes the cluster's kubeconfig. Empty means infra/local/cluster/.kubeconfig (ignored by git), so ~/.kube/config is never touched."
  type        = string
  default     = ""
}

variable "image" {
  description = "Locally built API image to load into the cluster's node, e.g. dummy-user-manager:local. Empty loads nothing."
  type        = string
  default     = ""
}

variable "image_id" {
  description = "Image ID of var.image (docker image inspect --format '{{.Id}}'). A new ID loads the image again, so a rebuild with the same tag reaches the node."
  type        = string
  default     = ""
}

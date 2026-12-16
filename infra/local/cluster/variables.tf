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

variable "ip_family" {
  description = "Addresses of the pods and of the Services: ipv4, ipv6 or dual."
  type        = string
  default     = "ipv4"

  validation {
    condition     = contains(["ipv4", "ipv6", "dual"], var.ip_family)
    error_message = "ip_family must be ipv4, ipv6 or dual."
  }
}

variable "images" {
  description = "Locally built images to load into the cluster's node: the name of each one, e.g. dummy-user-manager:local, and its ID (docker image inspect --format '{{.Id}}'). A new ID loads it again, so a rebuild with the same tag reaches the node."
  type        = map(string)
  default     = {}
}

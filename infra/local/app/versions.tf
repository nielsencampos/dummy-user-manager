terraform {
  required_version = ">= 1.9"

  required_providers {
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "~> 3.6"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.9"
    }
  }
}

# kubernetes_manifest reads the cluster's API schema while planning, so the cluster must exist
# before this stack is planned: that is why the cluster lives in its own stack (../cluster).
provider "kubernetes" {
  config_path    = var.kubeconfig_path
  config_context = var.context
}

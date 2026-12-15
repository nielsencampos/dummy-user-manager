terraform {
  required_version = ">= 1.9"

  # Pinned; the exact versions and their checksums are in .terraform.lock.hcl, which Dependabot
  # bumps.
  required_providers {
    helm = {
      source  = "hashicorp/helm"
      version = "~> 3.3"
    }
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

# The cluster must exist before this stack is planned (the providers connect to it): that is why
# the cluster lives in its own stack (../cluster).
provider "kubernetes" {
  config_path    = var.kubeconfig_path
  config_context = var.context
}

provider "helm" {
  kubernetes = {
    config_path    = var.kubeconfig_path
    config_context = var.context
  }
}

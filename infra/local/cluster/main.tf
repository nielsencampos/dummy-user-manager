# A throwaway kind cluster for testing the Helm chart in charts/, mainly its NetworkPolicies.
#
# The cluster is made with the kind CLI through terraform_data instead of a kind provider: loading
# the image needs the CLI anyway, so this stack adds no third-party provider, and the Kubernetes
# version is the default of the pinned kind release (or var.node_image), not of a library vendored
# in a provider.
#
# kind's default CNI, kindnet, enforces NetworkPolicy since kind v0.24, so no Calico is needed.
# scripts/k8s_netpol_check.sh proves it: it deletes the policies and shows the blocked traffic going
# through.

locals {
  kubeconfig_path = var.kubeconfig_path != "" ? abspath(var.kubeconfig_path) : abspath("${path.module}/.kubeconfig")
  context         = "kind-${var.cluster_name}"
}

resource "terraform_data" "cluster" {
  # Destroy-time provisioners may only read self, so everything they need is in the input.
  input = {
    name       = var.cluster_name
    node_image = var.node_image
    kubeconfig = local.kubeconfig_path
    config = yamlencode({
      kind       = "Cluster"
      apiVersion = "kind.x-k8s.io/v1alpha4"
      networking = { ipFamily = var.ip_family }
    })
  }

  provisioner "local-exec" {
    environment = { CONFIG = self.input.config }
    command = join(" ", compact([
      "printf '%s' \"$CONFIG\" |",
      "kind create cluster",
      "--name '${self.input.name}'",
      "--kubeconfig '${self.input.kubeconfig}'",
      self.input.node_image != "" ? "--image '${self.input.node_image}'" : "",
      "--config -",
      "--wait 180s",
    ]))
  }

  provisioner "local-exec" {
    when    = destroy
    command = "kind delete cluster --name '${self.input.name}' --kubeconfig '${self.input.kubeconfig}'"
  }
}

resource "terraform_data" "image" {
  for_each = var.images

  triggers_replace = [terraform_data.cluster.id, each.value]

  provisioner "local-exec" {
    command = "kind load docker-image '${each.key}' --name '${var.cluster_name}'"
  }
}

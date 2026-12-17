terraform {
  required_version = ">= 1.9"

  # Pinned; the exact version and its checksums are in .terraform.lock.hcl, which Dependabot bumps.
  required_providers {
    github = {
      source  = "integrations/github"
      version = "~> 6.13"
    }
  }
}

# The token comes from the environment, never from a file: GITHUB_TOKEN when set, otherwise the
# GitHub CLI's (gh auth token). A read-only plan works with either; apply needs the fine-grained
# token described in docs/infrastructure.md.
provider "github" {
  owner = var.owner
}

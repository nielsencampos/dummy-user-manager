variable "owner" {
  description = "Owner (user or organization) of the repository."
  type        = string
}

variable "repository" {
  description = "Name of the repository, which must already exist: it is imported, never created."
  type        = string
}

variable "description" {
  description = "Short description shown on the repository page."
  type        = string
}

variable "homepage" {
  description = "Website shown next to the description. Empty for none."
  type        = string
  default     = ""
}

variable "topics" {
  description = "Repository topics: lowercase letters, digits and hyphens, at most 20."
  type        = set(string)

  validation {
    condition     = length(var.topics) <= 20 && alltrue([for t in var.topics : can(regex("^[a-z0-9][a-z0-9-]{0,49}$", t))])
    error_message = "At most 20 topics, each lowercase letters, digits and hyphens (up to 50 characters)."
  }
}

variable "is_template" {
  description = "Whether the repository is a template (Use this template). True here; a project made from it usually is not."
  type        = bool
  default     = false
}

variable "main_ruleset_id" {
  description = "Id of an existing ruleset protecting the default branch, to import (gh api repos/OWNER/REPO/rulesets). Null when there is none: Terraform creates it."
  type        = number
  default     = null
}

variable "import_pages" {
  description = "Whether GitHub Pages is already on (gh api repos/OWNER/REPO/pages). False when it is not: Terraform turns it on."
  type        = bool
  default     = false
}

variable "required_check" {
  description = "Status check that must pass before merging into the default branch: the ci-ok job of .github/workflows/ci.yml."
  type        = string
  default     = "ci-ok"
}

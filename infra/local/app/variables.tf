variable "kubeconfig_path" {
  description = "Kubeconfig of the cluster (the kubeconfig_path output of the cluster stack)."
  type        = string
}

variable "context" {
  description = "kubectl context inside the kubeconfig (the context output of the cluster stack)."
  type        = string
  default     = "kind-dummy-user-manager"
}

variable "chart_path" {
  description = "Path of the Helm chart. Empty means the repository's charts/dummy-user-manager, the single source of truth."
  type        = string
  default     = ""
}

variable "namespace" {
  description = "Namespace to create and install into; it enforces Pod Security \"restricted\"."
  type        = string
  default     = "dummy-user-manager"
}

variable "release_name" {
  description = "Name of the Helm release, and so of the API's objects (dummy-user-manager, dummy-user-manager-postgres)."
  type        = string
  default     = "dummy-user-manager"
}

variable "image" {
  description = "The Python image as repository:tag, already loaded into the node (the cluster stack's images input); never pulled. The Go API and the MCP server take theirs from the same name and tag, with -go and -mcp after the name."
  type        = string
  default     = "dummy-user-manager:local"

  validation {
    condition     = can(regex("^(.+):([^:/]+)$", var.image)) && !endswith(var.image, ":latest")
    error_message = "image must be repository:tag with an exact tag, never latest."
  }
}

variable "api_implementation" {
  description = "python or go."
  type        = string
  default     = "python"
}

variable "mcp_enabled" {
  description = "Whether the MCP server runs too."
  type        = bool
  default     = false
}

variable "database_engine" {
  description = "postgresql or mysql."
  type        = string
  default     = "postgresql"

  validation {
    condition     = contains(["postgresql", "mysql"], var.database_engine)
    error_message = "database_engine must be postgresql or mysql."
  }
}

variable "database_mode" {
  description = "local: the chart's StatefulSet. external: the database at external_database_url, outside the cluster."
  type        = string
  default     = "local"

  validation {
    condition     = contains(["local", "external"], var.database_mode)
    error_message = "database_mode must be local or external."
  }
}

variable "external_database_url" {
  description = "With database_mode = \"external\": the database's URL (postgresql://user:password@host:5432/database, or mysql://...), stored in a Secret for the chart's externalDatabase.existingSecret."
  type        = string
  default     = ""
  sensitive   = true

  validation {
    condition     = var.database_mode != "external" || can(regex("^(postgres(ql)?|mysql)://", var.external_database_url))
    error_message = "database_mode = \"external\" needs external_database_url, a postgresql:// or mysql:// URL."
  }
}

variable "external_database_ca" {
  description = "With database_mode = \"external\": the CA certificate (PEM) that signed the database's, for externalDatabase.tls.existingSecret. Empty checks no certificate."
  type        = string
  default     = ""
}

variable "external_database_cidrs" {
  description = "With database_mode = \"external\": the database's addresses as CIDRs, the only ones the API's NetworkPolicy lets it reach, on the engine's port."
  type        = list(string)
  default     = []

  validation {
    condition     = var.database_mode != "external" || length(var.external_database_cidrs) > 0
    error_message = "database_mode = \"external\" needs external_database_cidrs, e.g. [\"172.18.0.10/32\"]."
  }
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

output "repository_url" {
  description = "URL of the managed repository."
  value       = github_repository.this.html_url
}

output "main_ruleset_id" {
  description = "Id of the default branch's ruleset (var.main_ruleset_id for a later import)."
  value       = github_repository_ruleset.main.ruleset_id
}

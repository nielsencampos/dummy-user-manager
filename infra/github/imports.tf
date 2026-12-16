# Everything here already exists on GitHub: it is imported, so the first plan changes nothing but
# what the configuration means to change. Import ids are the repository's name (the provider's
# owner is var.owner).

import {
  to = github_repository.this
  id = var.repository
}

import {
  to = github_repository_topics.this
  id = var.repository
}

import {
  to = github_repository_vulnerability_alerts.this
  id = var.repository
}

import {
  to = github_repository_dependabot_security_updates.this
  id = var.repository
}

import {
  to = github_workflow_repository_permissions.this
  id = var.repository
}

# Only when the ruleset already exists; otherwise apply creates it.
import {
  for_each = var.main_ruleset_id == null ? toset([]) : toset([tostring(var.main_ruleset_id)])
  to       = github_repository_ruleset.main
  id       = "${var.repository}:${each.value}"
}

# Only when Pages is already on. Its environment needs no import: creating one that exists updates it.
import {
  for_each = var.import_pages ? toset([var.repository]) : toset([])
  to       = github_repository_pages.this
  id       = each.value
}

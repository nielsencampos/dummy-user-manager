# The repository's settings, mirrored from what GitHub has today. The repository is never created
# nor deleted here: it is imported, and prevent_destroy refuses a plan that would replace it.
resource "github_repository" "this" {
  name         = var.repository
  description  = var.description
  homepage_url = var.homepage
  visibility   = "public"
  is_template  = var.is_template

  has_issues      = true
  has_projects    = true
  has_wiki        = true
  has_discussions = true

  # Every merge method stays on; the ruleset below allows the same three.
  allow_merge_commit          = true
  allow_squash_merge          = true
  allow_rebase_merge          = true
  allow_auto_merge            = false
  allow_update_branch         = false
  delete_branch_on_merge      = true
  merge_commit_title          = "MERGE_MESSAGE"
  merge_commit_message        = "PR_TITLE"
  squash_merge_commit_title   = "COMMIT_OR_PR_TITLE"
  squash_merge_commit_message = "COMMIT_MESSAGES"
  web_commit_signoff_required = false

  # Free on public repositories. Left alone: Advanced Security (not free) and the non-provider
  # patterns scan (off today; the provider does not read it back while it is off).
  security_and_analysis {
    secret_scanning {
      status = "enabled"
    }
    secret_scanning_push_protection {
      status = "enabled"
    }
  }

  # Topics, alerts and Pages have their own resources below (the attributes here are deprecated);
  # ignore_vulnerability_alerts_during_read is a deprecated provider-only flag, unset on import.
  lifecycle {
    prevent_destroy = true
    ignore_changes  = [pages, topics, vulnerability_alerts, ignore_vulnerability_alerts_during_read]
  }
}

resource "github_repository_topics" "this" {
  repository = github_repository.this.name
  topics     = var.topics
}

# Dependabot alerts, then Dependabot security updates (which need the alerts).
resource "github_repository_vulnerability_alerts" "this" {
  repository = github_repository.this.name
  enabled    = true
}

resource "github_repository_dependabot_security_updates" "this" {
  repository = github_repository.this.name
  enabled    = true

  depends_on = [github_repository_vulnerability_alerts.this]
}

# The site: the CI builds it (site/) and publishes it, with no branch in between.
resource "github_repository_pages" "this" {
  repository = github_repository.this.name
  build_type = "workflow"
}

# Only a v* tag may publish the site, so it never describes a version that is not released.
resource "github_repository_environment" "pages" {
  repository  = github_repository.this.name
  environment = "github-pages"

  deployment_branch_policy {
    protected_branches     = false
    custom_branch_policies = true
  }

  depends_on = [github_repository_pages.this]
}

resource "github_repository_environment_deployment_policy" "pages_tags" {
  repository  = github_repository.this.name
  environment = github_repository_environment.pages.environment
  tag_pattern = "v*"
}

# The GITHUB_TOKEN of workflows is read-only unless a job asks for more, and cannot approve PRs.
resource "github_workflow_repository_permissions" "this" {
  repository                       = github_repository.this.name
  default_workflow_permissions     = "read"
  can_approve_pull_request_reviews = false
}

# The default branch: changes only through a pull request whose required check passed, no force
# push, no deletion. Nobody bypasses it, the owner included (docs/adr/0013). In an emergency the owner
# can still turn the whole ruleset off in the settings, which is a step that leaves a trace.
resource "github_repository_ruleset" "main" {
  name        = "protect-main"
  repository  = github_repository.this.name
  target      = "branch"
  enforcement = "active"

  conditions {
    ref_name {
      include = ["~DEFAULT_BRANCH"]
      exclude = []
    }
  }

  rules {
    deletion         = true
    non_fast_forward = true

    pull_request {
      required_approving_review_count   = 0
      dismiss_stale_reviews_on_push     = false
      require_code_owner_review         = false
      require_last_push_approval        = false
      required_review_thread_resolution = false
      allowed_merge_methods             = ["merge", "squash", "rebase"]
    }

    # One aggregate check, so the required name never changes with the CI's Python matrix. Only
    # GitHub Actions (integration 15368) may report it.
    required_status_checks {
      strict_required_status_checks_policy = false

      required_check {
        context        = var.required_check
        integration_id = 15368
      }
    }
  }
}

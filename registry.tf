resource "google_artifact_registry_repository" "images" {
  repository_id = var.name
  location      = var.region
  format        = "DOCKER"
  description   = "Images for ${var.name}"

  cleanup_policy_dry_run = false

  # KEEP wins over DELETE, so this deletes everything except the newest N versions.
  cleanup_policies {
    id     = "delete-old"
    action = "DELETE"
    condition {
      tag_state  = "ANY"
      older_than = "86400s"
    }
  }
  cleanup_policies {
    id     = "keep-newest"
    action = "KEEP"
    most_recent_versions {
      keep_count = var.images_to_keep
    }
  }

  depends_on = [google_project_service.apis]
}

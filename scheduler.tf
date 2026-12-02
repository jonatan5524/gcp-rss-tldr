# Cloud Run Jobs have no built-in cron. Scheduler POSTs to the Cloud Run Admin API's :run
# endpoint. That is a Google API, so it needs an OAuth access token (not an OIDC token, which
# is for calling your own Cloud Run services).
resource "google_cloud_scheduler_job" "digest" {
  name        = var.name
  region      = var.region
  description = "Daily GCP release-notes digest"
  schedule    = var.schedule
  time_zone   = "UTC"

  attempt_deadline = "60s"
  retry_config {
    retry_count = 1
  }

  http_target {
    http_method = "POST"
    uri         = "https://run.googleapis.com/v2/projects/${var.project_id}/locations/${var.region}/jobs/${google_cloud_run_v2_job.digest.name}:run"

    oauth_token {
      service_account_email = google_service_account.scheduler.email
      scope                 = "https://www.googleapis.com/auth/cloud-platform"
    }
  }

  depends_on = [google_cloud_run_v2_job_iam_member.scheduler_runs_job]
}

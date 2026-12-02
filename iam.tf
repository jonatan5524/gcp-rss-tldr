# Three identities, deliberately not collapsed:
#   runtime   - what the container runs as: read 3 secrets, nothing else
#   scheduler - what Cloud Scheduler calls the Job as: run THIS job, nothing else
#   deploy    - what GitHub Actions (WIF) uses to run terraform: broad, see wif.tf

resource "google_service_account" "runtime" {
  account_id   = "${var.name}-runtime"
  display_name = "Cloud Run Job runtime"
  depends_on   = [google_project_service.apis]
}

resource "google_service_account" "scheduler" {
  account_id   = "${var.name}-scheduler"
  display_name = "Cloud Scheduler invoker"
  depends_on   = [google_project_service.apis]
}

resource "google_service_account" "deploy" {
  account_id   = "${var.name}-deploy"
  display_name = "GitHub Actions deploy (WIF)"
  depends_on   = [google_project_service.apis]
}

resource "google_secret_manager_secret_iam_member" "runtime_reads" {
  for_each   = toset(values(var.secret_names))
  secret_id  = each.value
  role       = "roles/secretmanager.secretAccessor"
  member     = "serviceAccount:${google_service_account.runtime.email}"
  depends_on = [google_project_service.apis]
}

resource "google_cloud_run_v2_job_iam_member" "scheduler_runs_job" {
  name     = google_cloud_run_v2_job.digest.name
  location = var.region
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.scheduler.email}"
}

output "wif_provider" {
  description = "GitHub Actions: workload_identity_provider"
  value       = google_iam_workload_identity_pool_provider.github.name
}

output "deploy_service_account" {
  description = "GitHub Actions: service_account"
  value       = google_service_account.deploy.email
}

output "image_repository" {
  description = "Push images here, tagged with the git SHA."
  value       = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.images.repository_id}"
}

output "job_name" {
  value = google_cloud_run_v2_job.digest.name
}

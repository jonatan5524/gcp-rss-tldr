resource "google_cloud_run_v2_job" "digest" {
  name                = var.name
  location            = var.region
  deletion_protection = false

  template {
    task_count = 1
    template {
      service_account = google_service_account.runtime.email
      max_retries     = 2
      timeout         = "600s"

      containers {
        image = var.image

        resources {
          limits = {
            cpu    = "1"
            memory = "512Mi" # 256Mi is too tight for openai + pydantic
          }
        }

        env {
          name  = "PRIMARY_MODEL"
          value = var.primary_model
        }
        env {
          name  = "FALLBACK_MODELS"
          value = join(",", var.fallback_models)
        }

        # Injected natively from Secret Manager at start: the container just reads os.environ.
        env {
          name = "TELEGRAM_BOT_TOKEN"
          value_source {
            secret_key_ref {
              secret  = var.secret_names.telegram_bot_token
              version = "latest"
            }
          }
        }
        env {
          name = "TELEGRAM_CHAT_ID"
          value_source {
            secret_key_ref {
              secret  = var.secret_names.telegram_chat_id
              version = "latest"
            }
          }
        }
        env {
          name = "OPENROUTER_API_KEY"
          value_source {
            secret_key_ref {
              secret  = var.secret_names.openrouter_api_key
              version = "latest"
            }
          }
        }
      }
    }
  }

  depends_on = [
    google_project_service.apis,
    google_secret_manager_secret_iam_member.runtime_reads,
  ]
}

variable "project_id" {
  type    = string
  default = "rss-tldr-gcp-jonatan"
}

variable "region" {
  type    = string
  default = "us-central1"
}

variable "name" {
  description = "Prefix for resource names."
  type        = string
  default     = "gcp-rss-tldr"
}

variable "github_repo" {
  description = "owner/repo allowed to deploy through Workload Identity Federation."
  type        = string
  default     = "jonatan5524/gcp-rss-tldr"
}

# Full image reference, tagged with the git SHA by CI. The default is Google's public hello
# image so the first (local) apply can create the Artifact Registry repo before any real image
# exists. It is a web server, so it would never exit as a Job: CI replaces it right after.
variable "image" {
  type    = string
  default = "us-docker.pkg.dev/cloudrun/container/hello"
}

# 05:00 UTC = 07:00 (winter) / 08:00 (summer) in Israel. Feed entries are stamped midnight
# Pacific (07:00/08:00 UTC), so this reports the previous Pacific day once. See CLAUDE.md.
variable "schedule" {
  type    = string
  default = "0 5 * * *"
}

variable "secret_names" {
  description = "Secrets created manually (README Setup). Terraform only grants access by name."
  type = object({
    telegram_bot_token = string
    telegram_chat_id   = string
    openrouter_api_key = string
  })
  default = {
    telegram_bot_token = "telegram_bot_token"
    telegram_chat_id   = "telegram_chat_id"
    openrouter_api_key = "openrouter_api_key"
  }
}

variable "primary_model" {
  type    = string
  default = "google/gemma-4-31b-it:free"
}

# Tried in order via OpenRouter's `models` fallback array. Free-model availability rotates.
variable "fallback_models" {
  type = list(string)
  default = [
    "nvidia/nemotron-3.5-lightning:free",
    "baidu/ernie-5.5-flash-preview:free",
  ]
}

variable "images_to_keep" {
  description = "Artifact Registry free tier is 0.5 GB and an image is ~155 MB."
  type        = number
  default     = 2
}

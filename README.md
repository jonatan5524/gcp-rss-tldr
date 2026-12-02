# GCP RSS TL;DR

A serverless bot that fetches GCP release notes from RSS/Atom, summarizes them via OpenRouter,
and posts to Telegram. GCP sibling of [aws-rss-tldr](https://github.com/jonatan5524/aws-rss-tldr)
— same shape, GCP-native services.

## Status

Deployed and running. A Cloud Run Job posts the previous Pacific day's release notes to Telegram
daily at 05:00 UTC (07:00/08:00 Israel time). CI builds and deploys on every merge to `main`.
Design rationale is below; feed details and the prompt are in `docs/feed-and-prompt.md`.

## Architecture

| Concern              | AWS version (`aws-rss-tldr`)        | This version (GCP)                                   |
|-----------------------|--------------------------------------|--------------------------------------------------------|
| Compute               | Lambda                               | Cloud Run Jobs                                        |
| Trigger               | EventBridge scheduled rule           | Cloud Scheduler → HTTP `:run` on the Job (OIDC)        |
| Secrets               | SSM Parameter Store, fetched via `boto3` in code | Secret Manager, injected natively as env vars (no SDK call) |
| Runtime identity      | IAM role (`ssm:GetParameter`, `kms:Decrypt`) | Dedicated service account (`secretmanager.secretAccessor` on 3 secrets only) |
| Deploy identity       | GitHub Actions OIDC → IAM role       | GitHub Actions Workload Identity Federation → deploy service account |
| Image/package build   | `null_resource`/`local-exec` Docker build inside Terraform, zip artifact | GitHub Actions builds & pushes container image, tagged by git SHA; Terraform only references the tag |
| Terraform state       | S3 bucket                            | GCS bucket in `us-central1` (only us-west1/central1/east1 are in the 5 GB free tier) |
| Region                | `il-central-1`                       | `us-central1`                                         |
| Retries               | Exception re-raised → EventBridge retries the Lambda invocation | Cloud Run Job `max_retries`                           |
| Resource sizing        | 256 MB memory, 600s timeout          | 1 vCPU, 256Mi memory, ~600s task timeout (parity)      |
| Base image             | AWS Lambda Python 3.12 runtime image | `python:3.12-slim`                                    |
| State store for dedup  | **None** — stateless, filters RSS entries published in the last 24h on each run | Same: stateless, no datastore |
| Source feed            | `https://aws.amazon.com/about-aws/whats-new/recent/feed/` | `https://docs.cloud.google.com/feeds/gcp-release-notes.xml` |
| Local dev              | `local_test.py` mocks `get_secret()` (SSM fetch) | Not needed — secrets are plain env vars, just `export` and run |
| GCP project            | n/a                                   | New, dedicated project                                 |
| CI workflow shape      | Single job: checkout → auth → `terraform plan`/`apply` | Single job: checkout → WIF auth → build & push image → `terraform plan`/`apply` referencing the new tag |

### Why this shape

- **Cloud Run Jobs, not Cloud Functions or a Cloud Run service**: this is a scheduled,
  run-to-completion batch task with no HTTP response to give. Jobs matches that directly;
  Functions/a Run service are built around request/response semantics and would need a fake
  HTTP wrapper around a task that returns nothing meaningful.
- **Cloud Scheduler → HTTP `:run` with OIDC**: there is no more direct native trigger for a
  Cloud Run Job (no built-in cron field on the resource itself, unlike a Kubernetes CronJob).
  This is Google's documented pattern for scheduling a Job.
- **No datastore**: the AWS version's README mentions DynamoDB but none exists in the actual
  Terraform/code — it's stateless, filtering the feed to the last 24h on every run. The GCP
  version inherits that; no dedup/state store to design or port.
- **Secrets created manually, Terraform only references names**: mirrors the AWS SSM setup —
  secret *values* never touch Terraform files or state.
- **Native secret injection over an SDK call**: Cloud Run Jobs can mount Secret Manager secrets
  directly as env vars at deploy time, so the container just reads `os.environ[...]` — simpler
  than the AWS version's dedicated `get_secret()`/`boto3` wrapper, and the idiomatic Cloud Run
  pattern.
- **Separate deploy vs. runtime service accounts**: the CI/deploy identity needs broad
  permissions (Run admin, Artifact Registry write, GCS state access); the Job's runtime identity
  needs only `secretmanager.secretAccessor` on three specific secrets. Collapsing them would let
  the running container's identity redeploy itself — unnecessary blast radius.
- **Workload Identity Federation over a service-account JSON key**: no long-lived credential
  stored in GitHub secrets; matches the AWS version, which already uses OIDC
  (`aws-actions/configure-aws-credentials` with `role-to-assume`), not a static key.
- **Image build in GitHub Actions, not Terraform**: Cloud Run Jobs needs an image already in
  Artifact Registry before Terraform can reference it — unlike Lambda's zip, which Terraform
  builds inline via `local-exec`. Keeping Terraform purely declarative (build elsewhere, deploy
  references a tag) avoids baking Docker calls into `.tf` files.
- **Git-SHA image tags, not `latest`**: `latest` leaves Terraform blind to image changes (the Job
  resource's image string never changes, so `apply` won't know to redeploy) and makes rollback
  guesswork. SHA tags give precise redeploys and trivial rollback.
- **New dedicated GCP project**: isolates free-tier accounting, IAM, and teardown blast radius
  from any other GCP work. Note: Cloud Scheduler's "3 free jobs/month" allowance is per *billing
  account*, not per project — check that pool isn't already used elsewhere on the same billing
  account.
- **`us-central1`**: a Tier 1 region with the best-documented Always Free coverage, and the same
  region as the state bucket. Latency is irrelevant for a daily batch job, so matching AWS's
  Tel Aviv region (`il-central-1`) buys nothing.

### Free tier

Expected to run comfortably within GCP's Always Free tier: one Cloud Run Job execution/day is a
tiny fraction of the monthly vCPU-second/GiB-second allowance; Cloud Scheduler needs only 1 of
the 3 free jobs/month (per billing account); Secret Manager access volume (3 secrets, read once
daily) is trivial. Artifact Registry's free tier is only 0.5 GB, so Terraform sets a cleanup
policy keeping the last 3 images. A $1 budget alert guards against surprises. Thresholds verified against Google's pricing pages on 2026-12-02: Cloud Run Jobs 240,000
vCPU-s + 450,000 GiB-s/month (us-central1), Cloud Scheduler 3 jobs per billing account, Secret
Manager 6 active versions + 10,000 accesses, Artifact Registry 0.5 GB, GCS 5 GB (us-central1,
us-east1, us-west1 only). Re-check occasionally; Google changes these.

## Prerequisites (anticipated)

- GCP project (new, dedicated) with billing enabled
- Terraform >= 1.6.0
- Telegram Bot Token (from [@BotFather](https://t.me/botfather))
- OpenRouter API Key (from [openrouter.ai](https://openrouter.ai/keys))
- GCS bucket for Terraform state (created once, manually — mirrors the AWS version's S3 step)
- Secret Manager secrets created once, manually (`telegram_bot_token`, `telegram_chat_id`,
  `openrouter_api_key`)
- Workload Identity Federation pool/provider (created by Terraform, not manually)

## Setup (one-time, manual)

Everything here is done once by hand with your own credentials. Terraform (applied by CI) takes
over after this. Billing-account permissions are deliberately kept out of Terraform and CI.

```bash
gcloud auth login
PROJECT=rss-tldr-gcp-jonatan          # must be globally unique
BILLING=<your-billing-account-id>     # gcloud billing accounts list
```

### 1. Project, billing, bootstrap APIs

Terraform needs `serviceusage` and `cloudresourcemanager` before it can enable any other API.
`billingbudgets` is used only for the budget command below.

```bash
gcloud projects create $PROJECT --name="gcp-rss-tldr"
gcloud billing projects link $PROJECT --billing-account=$BILLING
gcloud services enable serviceusage.googleapis.com cloudresourcemanager.googleapis.com \
  billingbudgets.googleapis.com --project=$PROJECT
```

### 2. Terraform state bucket

`us-central1` is one of the three regions covered by the 5 GB GCS free tier.

```bash
gcloud storage buckets create gs://$PROJECT-tfstate --project=$PROJECT \
  --location=us-central1 --uniform-bucket-level-access
gcloud storage buckets update gs://$PROJECT-tfstate --versioning
```

The CI deploy service account needs to read/write state. Grant it **here, not in Terraform**:
Terraform managing its own bucket grant fails, because refreshing a bucket IAM binding needs
`storage.buckets.getIamPolicy`, which `objectAdmin` lacks (and widening it is pointless). Run this
after the first `terraform apply` creates the account:

```bash
gcloud storage buckets add-iam-policy-binding gs://$PROJECT-tfstate \
  --member="serviceAccount:gcp-rss-tldr-deploy@$PROJECT.iam.gserviceaccount.com" \
  --role=roles/storage.objectAdmin
```

### 3. Budget alert

A budget must use the billing account's currency (check with
`gcloud billing accounts describe $BILLING --format="value(currencyCode)"`; ours is ILS, so
5 ILS is about $1.4). Pass `--billing-project` and the project *number*, otherwise gcloud bills
the API call to your default project and rejects the filter. The alert only emails; it does not
cap spending.

```bash
N=$(gcloud projects describe $PROJECT --format="value(projectNumber)")
gcloud billing budgets create --billing-account=$BILLING --billing-project=$PROJECT \
  --display-name="gcp-rss-tldr-guard" --budget-amount=5ILS \
  --filter-projects=projects/$N \
  --threshold-rule=percent=0.5 --threshold-rule=percent=1.0
```

### 4. Secrets

Create the bot with @BotFather, create a channel and add the bot as an admin. For a private
channel, post once and read the numeric `-100...` chat id from
`https://api.telegram.org/bot<TOKEN>/getUpdates` (a public channel can use `@channelname`).

Secret values never go in the repo, Terraform files or state. Terraform only grants access by
name. `read -s` keeps values out of shell history (zsh syntax):

```bash
for s in telegram_bot_token telegram_chat_id openrouter_api_key; do
  gcloud secrets create $s --project=$PROJECT \
    --replication-policy=user-managed --locations=us-central1
done
read -s "v?Telegram bot token: "; printf '%s' "$v" | gcloud secrets versions add telegram_bot_token --project=$PROJECT --data-file=-; unset v
read -s "v?Telegram chat id: ";   printf '%s' "$v" | gcloud secrets versions add telegram_chat_id   --project=$PROJECT --data-file=-; unset v
read -s "v?OpenRouter API key: "; printf '%s' "$v" | gcloud secrets versions add openrouter_api_key --project=$PROJECT --data-file=-; unset v
gcloud secrets list --project=$PROJECT
```

Keep at most 6 active secret versions (free tier); destroy old versions after rotating.

## First deploy (once, local) and CI

CI authenticates through Workload Identity Federation, which Terraform itself creates, so the
**first apply is run locally with your own credentials, before the deploy workflow ever runs**:

```bash
gcloud auth application-default login
terraform init
terraform plan      # review: ~31 resources, nothing destroyed
terraform apply     # deploys a placeholder image; the Scheduler job exists but the real image does not yet
```

After that, merging to `main` triggers `.github/workflows/deploy.yaml`: WIF auth -> build and push
`app:<git-sha>` -> `terraform plan` -> `terraform apply` with `-var image=<that tag>`. Pull requests
run `.github/workflows/ci.yaml` instead (tests, `terraform fmt`/`validate`, image build) with no
cloud credentials. The WIF provider path and deploy service account in `deploy.yaml` are
identifiers, not secrets; they come from `terraform output`.

The deploy identity is deliberately broad (it manages IAM), so the real security boundary is the
`main` branch ruleset (PR required, no force push). Don't weaken it.

## License

MIT

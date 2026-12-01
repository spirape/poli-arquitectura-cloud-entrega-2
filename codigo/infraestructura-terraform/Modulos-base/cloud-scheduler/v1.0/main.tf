# Módulo base: tarea programada que invoca un servicio de Cloud Run con OIDC.
resource "google_cloud_scheduler_job" "this" {
  name             = var.name
  project          = var.project_id
  region           = var.region
  schedule         = var.schedule
  time_zone        = "America/Bogota"
  attempt_deadline = "60s"

  retry_config {
    retry_count          = 2
    min_backoff_duration = "10s"
    max_backoff_duration = "60s"
  }

  http_target {
    http_method = "POST"
    uri         = var.uri
    oidc_token {
      service_account_email = var.service_account
      audience              = var.audience
    }
  }
}

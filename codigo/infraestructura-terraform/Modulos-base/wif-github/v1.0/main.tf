# Módulo base wif-github v1.0 (Entrega 3): el pipeline de GitHub Actions se
# autentica en GCP con Workload Identity Federation, sin llaves JSON.
#
#  - El proveedor OIDC solo acepta tokens del repositorio indicado y de la rama
#    principal (attribute_condition): un fork o una rama de PR no pueden desplegar.
#  - La cuenta sa-github-deploy tiene solo lo que el despliegue necesita:
#    publicar imágenes en UN repositorio de Artifact Registry, crear revisiones y
#    mover tráfico en Cloud Run, actuar como las identidades de las funciones
#    (y nada más) y leer métricas para el análisis del canary.

resource "google_iam_workload_identity_pool" "github" {
  project                   = var.project_id
  workload_identity_pool_id = var.pool_id
  display_name              = "GitHub Actions"
  description               = "Identidades federadas del pipeline (sin llaves)"
}

resource "google_iam_workload_identity_pool_provider" "github" {
  project                            = var.project_id
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "github-oidc"
  display_name                       = "GitHub OIDC"

  attribute_mapping = {
    "google.subject"       = "assertion.sub"
    "attribute.repository" = "assertion.repository"
    "attribute.ref"        = "assertion.ref"
    "attribute.actor"      = "assertion.actor"
  }
  # Solo este repositorio y su rama principal.
  attribute_condition = "assertion.repository == \"${var.repositorio}\" && assertion.ref == \"refs/heads/${var.rama}\""

  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}

resource "google_service_account" "deploy" {
  project      = var.project_id
  account_id   = "sa-github-deploy"
  display_name = "Despliegue desde GitHub Actions (WIF)"
}

# El repositorio de GitHub puede actuar como sa-github-deploy (y nadie más).
resource "google_service_account_iam_member" "wif" {
  service_account_id = google_service_account.deploy.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/attribute.repository/${var.repositorio}"
}

# Publicar imágenes solo en el repositorio de las funciones.
resource "google_artifact_registry_repository_iam_member" "writer" {
  project    = var.project_id
  location   = var.region
  repository = var.artifact_repository
  role       = "roles/artifactregistry.writer"
  member     = "serviceAccount:${google_service_account.deploy.email}"
}

# Crear revisiones y mover tráfico (sin permisos de IAM sobre los servicios).
resource "google_project_iam_member" "run_developer" {
  project = var.project_id
  role    = "roles/run.developer"
  member  = "serviceAccount:${google_service_account.deploy.email}"
}

# Leer métricas para el análisis del canary (solo lectura).
resource "google_project_iam_member" "monitoring_viewer" {
  project = var.project_id
  role    = "roles/monitoring.viewer"
  member  = "serviceAccount:${google_service_account.deploy.email}"
}

# Desplegar una revisión exige actuar como la identidad de la función; se concede
# sobre cada cuenta de servicio, no sobre todo el proyecto.
resource "google_service_account_iam_member" "act_as" {
  for_each           = toset(var.runtime_service_accounts)
  service_account_id = "projects/${var.project_id}/serviceAccounts/${each.value}"
  role               = "roles/iam.serviceAccountUser"
  member             = "serviceAccount:${google_service_account.deploy.email}"
}

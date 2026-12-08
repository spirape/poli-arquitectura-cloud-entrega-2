# Ejemplo de violación para la evidencia F2: copiarlo como .tf en una rama de
# PR hace fallar el job de políticas (ingress público, imagen latest y allUsers).
resource "google_cloud_run_v2_service" "publico" {
  name     = "fn-publica"
  location = "us-east1"
  ingress  = "INGRESS_TRAFFIC_ALL"
  template {
    containers { image = "us-east1-docker.pkg.dev/demo/funciones/funciones-novedades:latest" }
  }
}

resource "google_cloud_run_v2_service_iam_member" "todos" {
  name     = google_cloud_run_v2_service.publico.name
  location = "us-east1"
  role     = "roles/run.invoker"
  member   = "allUsers"
}

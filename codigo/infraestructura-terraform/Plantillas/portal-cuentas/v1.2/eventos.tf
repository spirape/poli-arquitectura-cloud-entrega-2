# =============================================================================
# Plantilla portal-cuentas v1.2 · flujo serverless (v1.1) + entrega continua (Entrega 3).
# Se suma a los archivos de v1.0 (red, Cloud SQL, Redis, balanceadores, VPN),
# que no cambian salvo el backend del balanceador interno (ver ilb.tf).
# Reutiliza: module.vpc, module.snet_app, module.cloud_sql, module.redis,
# module.secretos y module.iam de la Entrega 1.
# =============================================================================

locals {
  imagen_funciones = "${var.region}-docker.pkg.dev/${var.project_id}/funciones/funciones-novedades:${var.version_funciones}"

  # Mismo bloque de red de la Entrega 1: IP de snet-app y salida por la VPC.
  egress_vpc = {
    network    = module.vpc.self_link
    subnetwork = module.snet_app.self_link
    egress     = "ALL_TRAFFIC"
  }

  env_comun = {
    GOOGLE_CLOUD_PROJECT = var.project_id
    DB_HOST              = module.cloud_sql.private_ip
    DB_NAME              = "portal"
    DB_USER              = "app_novedades"
    TEMA_NOVEDADES       = "novedades-academicas"
  }
}

# APIs nuevas que usa el flujo (las de la Entrega 1 ya están habilitadas).
resource "google_project_service" "eventos" {
  for_each           = toset(["pubsub.googleapis.com", "cloudscheduler.googleapis.com", "admin.googleapis.com"])
  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

# --- Identidades: una por función o integración ------------------------------
resource "google_service_account" "fn_ingesta" {
  project      = var.project_id
  account_id   = "sa-fn-ingesta"
  display_name = "Función de ingesta de novedades (y barrido)"
}

resource "google_service_account" "pubsub_push" {
  project      = var.project_id
  account_id   = "sa-pubsub-push"
  display_name = "Identidad OIDC de la suscripción push"
}

resource "google_service_account" "scheduler" {
  project      = var.project_id
  account_id   = "sa-scheduler-barrido"
  display_name = "Identidad OIDC de Cloud Scheduler"
}

# --- Secretos: Terraform crea el contenedor, nunca el valor ------------------
# (los ids salen del módulo secret-manager de la Entrega 1; ver dev.tfvars)
locals {
  accesos_secretos = {
    "ingesta-hmac-actual"   = { sa = google_service_account.fn_ingesta.email, secreto = "hmac-academico-actual" }
    "ingesta-hmac-anterior" = { sa = google_service_account.fn_ingesta.email, secreto = "hmac-academico-anterior" }
    "ingesta-db"            = { sa = google_service_account.fn_ingesta.email, secreto = "db-novedades-password" }
    "ingesta-sal"           = { sa = google_service_account.fn_ingesta.email, secreto = "sal-huella" }
    "aprovisionador-db"     = { sa = module.iam.sa_emails["workspace"], secreto = "db-novedades-password" }
  }
}

resource "google_secret_manager_secret_iam_member" "accesos" {
  for_each  = local.accesos_secretos
  project   = var.project_id
  secret_id = module.secretos.ids[each.value.secreto]
  role      = "roles/secretmanager.secretAccessor" # solo ese secreto, no todo el proyecto
  member    = "serviceAccount:${each.value.sa}"
}

# --- 1. Función de ingesta (equivalente a API Gateway + función) -------------
module "fn_ingesta" {
  source          = "./modules/cloud-run-v1.2"
  name            = "fn-ingesta-novedades"
  project_id      = var.project_id
  region          = var.region
  image           = local.imagen_funciones
  function_target = "recibir_novedad"
  service_account = google_service_account.fn_ingesta.email

  ingress              = "INGRESS_TRAFFIC_INTERNAL_ONLY" # solo balanceador interno y VPC
  invoker_iam_disabled = true                            # autentica el código (HMAC)

  min_instances   = var.fn_ingesta_min # dev 0 · prod 1 (sin cold start en horario)
  max_instances   = 5
  concurrency     = 20 # trabajo corto y de E/S: una instancia atiende varias
  timeout_seconds = 15
  vpc_egress      = local.egress_vpc

  env = merge(local.env_comun, {
    REDIS_HOST        = module.redis.host
    LIMITE_POR_MINUTO = "300" # 5 solicitudes/s por cliente
    DB_POOL_MAX       = "2"
  })
  secret_env = {
    HMAC_SECRETO_ACTUAL   = module.secretos.ids["hmac-academico-actual"]
    HMAC_SECRETO_ANTERIOR = module.secretos.ids["hmac-academico-anterior"]
    DB_PASSWORD           = module.secretos.ids["db-novedades-password"]
    SAL_HUELLA            = module.secretos.ids["sal-huella"] # sal del hash del documento
  }
  labels     = local.labels
  depends_on = [google_secret_manager_secret_iam_member.accesos]
}

# --- 2. Función aprovisionadora (consumidor del evento) ----------------------
module "fn_aprovisionador" {
  source          = "./modules/cloud-run-v1.2"
  name            = "fn-aprovisionador"
  project_id      = var.project_id
  region          = var.region
  image           = local.imagen_funciones
  function_target = "procesar_novedad"
  # Identidad sa-workspace de la Entrega 1: tiene el rol personalizado en Workspace.
  service_account = module.iam.sa_emails["workspace"]

  ingress         = "INGRESS_TRAFFIC_INTERNAL_ONLY" # Pub/Sub del mismo proyecto cuenta como interno
  invokers        = ["serviceAccount:${google_service_account.pubsub_push.email}"]
  min_instances   = 0
  max_instances   = var.fn_aprovisionador_max # techo de llamadas simultáneas a Workspace
  concurrency     = 1                         # una novedad por instancia: fácil de razonar
  timeout_seconds = 50                        # < ack_deadline (60 s) de la suscripción
  vpc_egress      = local.egress_vpc

  env = merge(local.env_comun, {
    DOMINIO_WORKSPACE  = "polinatacion.test.co"
    LEASE_S            = "120"
    DB_POOL_MAX        = "1"
    WORKSPACE_SIMULADO = var.workspace_simulado ? "1" : "0" # true solo en pruebas de carga
  })
  secret_env = { DB_PASSWORD = module.secretos.ids["db-novedades-password"] }
  labels     = local.labels
  depends_on = [google_secret_manager_secret_iam_member.accesos]
}

# --- 3. Evento: tema, suscripción push, reintentos y DLQ ---------------------
module "novedades" {
  source                = "./modules/pubsub-eventos-v1.0"
  project_id            = var.project_id
  region                = var.region
  topic_name            = "novedades-academicas"
  push_endpoint         = module.fn_aprovisionador.uri
  push_audience         = module.fn_aprovisionador.uri
  push_service_account  = google_service_account.pubsub_push.email
  ack_deadline_seconds  = 60
  min_backoff           = "10s"
  max_backoff           = "600s"
  max_delivery_attempts = 5
  publisher_members     = ["serviceAccount:${google_service_account.fn_ingesta.email}"]
  labels                = local.labels
  depends_on            = [google_project_service.eventos]
}

# --- 4. Barrido de la bandeja de salida (outbox) -----------------------------
module "fn_barrido" {
  source          = "./modules/cloud-run-v1.2"
  name            = "fn-barrido-pendientes"
  project_id      = var.project_id
  region          = var.region
  image           = local.imagen_funciones
  function_target = "barrer_pendientes"
  service_account = google_service_account.fn_ingesta.email # mismos permisos: BD + publicar
  ingress         = "INGRESS_TRAFFIC_INTERNAL_ONLY"
  invokers        = ["serviceAccount:${google_service_account.scheduler.email}"]
  max_instances   = 1
  concurrency     = 1
  timeout_seconds = 60
  vpc_egress      = local.egress_vpc
  env             = merge(local.env_comun, { DB_POOL_MAX = "1" })
  secret_env      = { DB_PASSWORD = module.secretos.ids["db-novedades-password"] }
  labels          = local.labels
}

module "barrido_programado" {
  source          = "./modules/cloud-scheduler-v1.0"
  name            = "barrido-novedades-${var.ambiente}"
  project_id      = var.project_id
  region          = var.region
  schedule        = "*/5 * * * *"
  uri             = module.fn_barrido.uri
  audience        = module.fn_barrido.uri
  service_account = google_service_account.scheduler.email
  depends_on      = [google_project_service.eventos]
}

# --- 5. Observabilidad ---------------------------------------------------------
module "monitoreo_eventos" {
  source            = "./modules/monitoreo-eventos-v1.0"
  project_id        = var.project_id
  ambiente          = var.ambiente
  email_alertas     = var.email_alertas
  push_subscription = module.novedades.subscription_name
  dlq_subscription  = module.novedades.dlq_subscription_name
  servicio_ingesta  = module.fn_ingesta.name
}

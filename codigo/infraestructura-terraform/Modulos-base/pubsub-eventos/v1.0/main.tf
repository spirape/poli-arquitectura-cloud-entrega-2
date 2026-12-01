# Módulo base: tema de eventos + suscripción push con reintentos y DLQ.
# Patrón: un tema por tipo de hecho de negocio; la DLQ es un tema aparte con
# una suscripción pull para revisar y reprocesar manualmente.

data "google_project" "this" {
  project_id = var.project_id
}

locals {
  # Agente de servicio de Pub/Sub: es quien mueve los mensajes a la DLQ.
  pubsub_agent = "serviceAccount:service-${data.google_project.this.number}@gcp-sa-pubsub.iam.gserviceaccount.com"
}

resource "google_pubsub_topic" "eventos" {
  name                       = var.topic_name
  project                    = var.project_id
  message_retention_duration = "86400s" # 24 h: permite seek/replay ante un error de despliegue
  labels                     = var.labels

  # Los mensajes no salen de la región aprobada por la política de organización.
  message_storage_policy {
    allowed_persistence_regions = [var.region]
  }
}

resource "google_pubsub_topic" "dlq" {
  name    = "${var.topic_name}-dlq"
  project = var.project_id
  labels  = var.labels
  message_storage_policy {
    allowed_persistence_regions = [var.region]
  }
}

resource "google_pubsub_subscription" "push" {
  name    = "${var.topic_name}-push"
  project = var.project_id
  topic   = google_pubsub_topic.eventos.id
  labels  = var.labels

  # Debe ser mayor que el timeout del consumidor: si vence, Pub/Sub reentrega.
  ack_deadline_seconds       = var.ack_deadline_seconds
  message_retention_duration = "604800s" # 7 días sin consumir antes de perderse
  expiration_policy {
    ttl = "" # la suscripción nunca expira por inactividad (fuera de temporada)
  }

  push_config {
    push_endpoint = var.push_endpoint
    # Pub/Sub firma cada entrega con un token OIDC de esta cuenta; Cloud Run lo
    # valida con IAM (run.invoker) antes de ejecutar el código.
    oidc_token {
      service_account_email = var.push_service_account
      audience              = var.push_audience
    }
  }

  # Backoff exponencial entre reentregas (nack o 5xx): 10 s, 20 s, 40 s ... hasta 600 s.
  retry_policy {
    minimum_backoff = var.min_backoff
    maximum_backoff = var.max_backoff
  }

  # Después de N intentos el mensaje va a la DLQ y deja de bloquear al resto.
  dead_letter_policy {
    dead_letter_topic     = google_pubsub_topic.dlq.id
    max_delivery_attempts = var.max_delivery_attempts # mínimo permitido 5, máximo 100
  }
}

# Suscripción pull para inspeccionar la DLQ (alertas + reproceso manual).
resource "google_pubsub_subscription" "dlq_revision" {
  name                       = "${var.topic_name}-dlq-revision"
  project                    = var.project_id
  topic                      = google_pubsub_topic.dlq.id
  ack_deadline_seconds       = 60
  message_retention_duration = "604800s"
  expiration_policy {
    ttl = ""
  }
  labels = var.labels
}

# --- IAM a nivel de recurso (no de proyecto) ---------------------------------

# Solo los publicadores declarados pueden escribir en el tema.
resource "google_pubsub_topic_iam_member" "publicadores" {
  for_each = toset(var.publisher_members)
  project  = var.project_id
  topic    = google_pubsub_topic.eventos.name
  role     = "roles/pubsub.publisher"
  member   = each.value
}

# El agente de Pub/Sub necesita publicar en la DLQ y suscribirse a la original
# para poder reenviar los mensajes agotados.
resource "google_pubsub_topic_iam_member" "dlq_publisher" {
  project = var.project_id
  topic   = google_pubsub_topic.dlq.name
  role    = "roles/pubsub.publisher"
  member  = local.pubsub_agent
}

resource "google_pubsub_subscription_iam_member" "dlq_subscriber" {
  project      = var.project_id
  subscription = google_pubsub_subscription.push.name
  role         = "roles/pubsub.subscriber"
  member       = local.pubsub_agent
}

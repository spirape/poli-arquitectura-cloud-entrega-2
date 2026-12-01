# Módulo base: observabilidad del flujo de eventos.
# Métricas basadas en logs (a partir de los logs JSON de las funciones),
# alertas sobre Pub/Sub y Cloud Run, y un SLO de disponibilidad de la ingesta.

locals {
  run_logs = "resource.type=\"cloud_run_revision\" AND resource.labels.service_name=~\"^fn-\""
}

# --- Métricas basadas en logs -------------------------------------------------
resource "google_logging_metric" "resultado" {
  project = var.project_id
  name    = "novedades_resultado"
  filter  = "${local.run_logs} AND jsonPayload.evento=~\"^novedad\\\\.(completada|fallida|reintento|descartada)$\""
  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "INT64"
    labels {
      key        = "resultado"
      value_type = "STRING"
    }
    labels {
      key        = "tipo"
      value_type = "STRING"
    }
  }
  label_extractors = {
    resultado = "EXTRACT(jsonPayload.evento)"
    tipo      = "EXTRACT(jsonPayload.tipo)"
  }
}

resource "google_logging_metric" "latencia" {
  project         = var.project_id
  name            = "novedades_latencia_e2e_ms"
  filter          = "${local.run_logs} AND jsonPayload.evento=\"novedad.completada\""
  value_extractor = "EXTRACT(jsonPayload.latencia_e2e_ms)" # creada_en -> COMPLETADA
  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "DISTRIBUTION"
    unit        = "ms"
  }
  bucket_options {
    exponential_buckets {
      num_finite_buckets = 20
      growth_factor      = 2
      scale              = 10 # 10 ms, 20 ms, 40 ms ... ~5,2 millones de ms
    }
  }
}

resource "google_logging_metric" "auth_rechazada" {
  project = var.project_id
  name    = "novedades_autenticacion_rechazada"
  filter  = "${local.run_logs} AND jsonPayload.evento=\"autenticacion.rechazada\""
  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "INT64"
  }
}

# --- Canal de notificación ---------------------------------------------------
resource "google_monitoring_notification_channel" "ti" {
  project      = var.project_id
  display_name = "Equipo de TI - ${var.ambiente}"
  type         = "email"
  labels = {
    email_address = var.email_alertas
  }
}

# --- Alertas -------------------------------------------------------------------
resource "google_monitoring_alert_policy" "dlq" {
  project      = var.project_id
  display_name = "[${var.ambiente}] Mensajes en la DLQ de novedades"
  combiner     = "OR"
  conditions {
    display_name = "num_undelivered_messages > 0"
    condition_threshold {
      filter          = "resource.type=\"pubsub_subscription\" AND resource.labels.subscription_id=\"${var.dlq_subscription}\" AND metric.type=\"pubsub.googleapis.com/subscription/num_undelivered_messages\""
      comparison      = "COMPARISON_GT"
      threshold_value = 0
      duration        = "300s"
      aggregations {
        alignment_period   = "60s"
        per_series_aligner = "ALIGN_MAX"
      }
    }
  }
  documentation {
    content   = "Hay novedades que agotaron sus reintentos. Revisar ultimo_error en la tabla novedad y el runbook de reproceso."
    mime_type = "text/markdown"
  }
  notification_channels = [google_monitoring_notification_channel.ti.id]
}

resource "google_monitoring_alert_policy" "antiguedad" {
  project      = var.project_id
  display_name = "[${var.ambiente}] Novedades sin procesar hace más de 15 min"
  combiner     = "OR"
  conditions {
    display_name = "oldest_unacked_message_age > 900 s"
    condition_threshold {
      filter          = "resource.type=\"pubsub_subscription\" AND resource.labels.subscription_id=\"${var.push_subscription}\" AND metric.type=\"pubsub.googleapis.com/subscription/oldest_unacked_message_age\""
      comparison      = "COMPARISON_GT"
      threshold_value = 900
      duration        = "300s"
      aggregations {
        alignment_period   = "60s"
        per_series_aligner = "ALIGN_MAX"
      }
    }
  }
  notification_channels = [google_monitoring_notification_channel.ti.id]
}

resource "google_monitoring_alert_policy" "fallidas" {
  project      = var.project_id
  display_name = "[${var.ambiente}] Novedades con error permanente"
  combiner     = "OR"
  conditions {
    display_name = "novedad.fallida > 0 en 10 min"
    condition_threshold {
      filter          = "resource.type=\"cloud_run_revision\" AND metric.type=\"logging.googleapis.com/user/${google_logging_metric.resultado.name}\" AND metric.labels.resultado=\"novedad.fallida\""
      comparison      = "COMPARISON_GT"
      threshold_value = 0
      duration        = "0s"
      aggregations {
        alignment_period     = "600s"
        per_series_aligner   = "ALIGN_SUM"
        cross_series_reducer = "REDUCE_SUM"
      }
    }
  }
  notification_channels = [google_monitoring_notification_channel.ti.id]
}

resource "google_monitoring_alert_policy" "auth" {
  project      = var.project_id
  display_name = "[${var.ambiente}] Firmas rechazadas en la API de novedades"
  combiner     = "OR"
  conditions {
    display_name = "> 10 rechazos en 5 min"
    condition_threshold {
      filter          = "resource.type=\"cloud_run_revision\" AND metric.type=\"logging.googleapis.com/user/${google_logging_metric.auth_rechazada.name}\""
      comparison      = "COMPARISON_GT"
      threshold_value = 10
      duration        = "0s"
      aggregations {
        alignment_period     = "300s"
        per_series_aligner   = "ALIGN_SUM"
        cross_series_reducer = "REDUCE_SUM"
      }
    }
  }
  notification_channels = [google_monitoring_notification_channel.ti.id]
}

# --- SLO de disponibilidad de la ingesta --------------------------------------
resource "google_monitoring_custom_service" "novedades" {
  project      = var.project_id
  service_id   = "novedades-${var.ambiente}"
  display_name = "Flujo de novedades (${var.ambiente})"
}

resource "google_monitoring_slo" "ingesta_disponibilidad" {
  project             = var.project_id
  service             = google_monitoring_custom_service.novedades.service_id
  slo_id              = "ingesta-disponibilidad"
  display_name        = "99,5 % de solicitudes válidas sin error 5xx (28 días)"
  goal                = var.slo_disponibilidad
  rolling_period_days = 28
  request_based_sli {
    good_total_ratio {
      # Total: todo lo que no es error del cliente; malas: respuestas 5xx.
      total_service_filter = "metric.type=\"run.googleapis.com/request_count\" resource.type=\"cloud_run_revision\" resource.label.\"service_name\"=\"${var.servicio_ingesta}\" metric.label.\"response_code_class\"!=\"4xx\""
      bad_service_filter   = "metric.type=\"run.googleapis.com/request_count\" resource.type=\"cloud_run_revision\" resource.label.\"service_name\"=\"${var.servicio_ingesta}\" metric.label.\"response_code_class\"=\"5xx\""
    }
  }
}

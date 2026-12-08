# Módulo base slo-avanzado v1.0 (Entrega 3): completa la observabilidad de la
# Entrega 2 (módulo monitoreo-eventos) con:
#  - SLO de latencia de la ingesta (proporción de solicitudes bajo un umbral);
#  - alertas por tasa de consumo del presupuesto de error (burn rate) rápida y lenta;
#  - un panel con p50/p95/p99 por revisión, que es lo que mira el canary.

locals {
  filtro_run = "resource.type=\"cloud_run_revision\" AND resource.labels.service_name=\"${var.servicio_ingesta}\""
}

resource "google_monitoring_slo" "ingesta_latencia" {
  project             = var.project_id
  service             = var.servicio_monitoring
  slo_id              = "ingesta-latencia"
  display_name        = "${var.slo_latencia * 100} % de solicitudes en menos de ${var.umbral_latencia_ms} ms (28 días)"
  goal                = var.slo_latencia
  rolling_period_days = 28
  request_based_sli {
    distribution_cut {
      distribution_filter = "metric.type=\"run.googleapis.com/request_latencies\" resource.type=\"cloud_run_revision\" resource.label.\"service_name\"=\"${var.servicio_ingesta}\""
      range {
        max = var.umbral_latencia_ms
      }
    }
  }
}

# Burn rate: velocidad a la que se consume el presupuesto de error del SLO de
# disponibilidad. Ventana corta y umbral alto = incidente que agota el
# presupuesto en horas; ventana larga y umbral bajo = degradación sostenida.
resource "google_monitoring_alert_policy" "burn_rate" {
  for_each = {
    rapida = { ventana = "3600s", umbral = var.burn_rate_rapida, severidad = "CRITICAL" }
    lenta  = { ventana = "21600s", umbral = var.burn_rate_lenta, severidad = "WARNING" }
  }
  project      = var.project_id
  display_name = "Consumo ${each.key} del presupuesto de error - ingesta (${var.ambiente})"
  combiner     = "OR"
  severity     = each.value.severidad
  conditions {
    display_name = "burn rate > ${each.value.umbral} en ${each.value.ventana}"
    condition_threshold {
      filter          = "select_slo_burn_rate(\"projects/${var.project_id}/services/${var.servicio_monitoring}/serviceLevelObjectives/${var.slo_disponibilidad_id}\", \"${each.value.ventana}\")"
      comparison      = "COMPARISON_GT"
      threshold_value = each.value.umbral
      duration        = "0s"
    }
  }
  documentation {
    content   = "El SLO de disponibilidad de la ingesta consume su presupuesto de error más rápido de lo sostenible. Revisar la última revisión desplegada (canary) y, si coincide, volver a la revisión estable: gcloud run services update-traffic ${var.servicio_ingesta} --to-revisions=<estable>=100. Congelar despliegues hasta recuperar el presupuesto."
    mime_type = "text/markdown"
  }
  notification_channels = [var.canal_notificacion]
}

resource "google_monitoring_dashboard" "release" {
  project = var.project_id
  dashboard_json = jsonencode({
    displayName = "Ingesta de novedades - releases (${var.ambiente})"
    mosaicLayout = {
      columns = 12
      tiles = [
        for i, p in ["50", "95", "99"] : {
          xPos   = 4 * i
          yPos   = 0
          width  = 4
          height = 4
          widget = {
            title = "Latencia p${p} por revisión (ms)"
            xyChart = {
              dataSets = [{
                plotType = "LINE"
                timeSeriesQuery = {
                  timeSeriesFilter = {
                    filter = "metric.type=\"run.googleapis.com/request_latencies\" AND ${local.filtro_run}"
                    aggregation = {
                      alignmentPeriod    = "60s"
                      perSeriesAligner   = "ALIGN_DELTA"
                      crossSeriesReducer = "REDUCE_PERCENTILE_${p}"
                      groupByFields      = ["resource.label.\"revision_name\""]
                    }
                  }
                }
              }]
            }
          }
        }
      ]
    }
  })
}

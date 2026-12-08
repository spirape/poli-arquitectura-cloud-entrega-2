# SLO de latencia, alertas por consumo del presupuesto de error y panel p50/p95/p99
# por revisión (lo que mira el análisis del canary).
module "slo_avanzado" {
  source              = "./modules/slo-avanzado-v1.0"
  project_id          = var.project_id
  ambiente            = var.ambiente
  servicio_ingesta    = module.fn_ingesta.name
  servicio_monitoring = "novedades-${var.ambiente}" # creado por monitoreo-eventos v1.0
  canal_notificacion  = module.monitoreo_eventos.canal_id
  umbral_latencia_ms  = 1000
  slo_latencia        = 0.95
  depends_on          = [module.monitoreo_eventos]
}

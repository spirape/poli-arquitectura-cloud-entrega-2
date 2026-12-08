variable "project_id" { type = string }
variable "ambiente" { type = string }
variable "servicio_ingesta" { type = string }
variable "servicio_monitoring" {
  type        = string
  description = "service_id del servicio personalizado de Monitoring (módulo monitoreo-eventos)."
}
variable "slo_disponibilidad_id" {
  type    = string
  default = "ingesta-disponibilidad"
}
variable "canal_notificacion" { type = string }
variable "slo_latencia" {
  type    = number
  default = 0.95
}
variable "umbral_latencia_ms" {
  type    = number
  default = 1000
}
variable "burn_rate_rapida" {
  type    = number
  default = 10
}
variable "burn_rate_lenta" {
  type    = number
  default = 2
}

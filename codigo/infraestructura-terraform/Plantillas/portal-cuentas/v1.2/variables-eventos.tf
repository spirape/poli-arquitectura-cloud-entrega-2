variable "version_funciones" {
  type        = string
  description = "Tag inmutable (sha corto del commit) de la imagen funciones-novedades."
}
variable "fn_ingesta_min" {
  type    = number
  default = 0
}
variable "fn_aprovisionador_max" {
  type    = number
  default = 3
}
variable "email_alertas" { type = string }
variable "cidr_onprem" {
  type    = string
  default = "192.168.10.0/24"
}
variable "workspace_simulado" {
  type        = bool
  default     = false
  description = "Solo dev/qa: no llama a la API de Workspace (pruebas de carga sin licencias)."
}
variable "repositorio_github" {
  type        = string
  default     = "spirape/poli-arquitectura-cloud-entrega-2"
  description = "Único repositorio autorizado a desplegar por WIF (v1.2)."
}

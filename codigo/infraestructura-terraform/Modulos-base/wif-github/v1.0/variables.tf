variable "project_id" { type = string }
variable "region" { type = string }
variable "repositorio" {
  type        = string
  description = "owner/nombre del repositorio de GitHub autorizado."
}
variable "rama" {
  type    = string
  default = "main"
}
variable "pool_id" {
  type    = string
  default = "github-actions"
}
variable "artifact_repository" {
  type        = string
  description = "Id del repositorio de Artifact Registry donde el pipeline publica."
}
variable "runtime_service_accounts" {
  type        = list(string)
  description = "Correos de las cuentas de servicio de las funciones (actAs)."
}

variable "project_id" { type = string }
variable "ambiente" { type = string }
variable "email_alertas" { type = string }
variable "push_subscription" { type = string }
variable "dlq_subscription" { type = string }
variable "servicio_ingesta" { type = string }
variable "slo_disponibilidad" {
  type    = number
  default = 0.995
}

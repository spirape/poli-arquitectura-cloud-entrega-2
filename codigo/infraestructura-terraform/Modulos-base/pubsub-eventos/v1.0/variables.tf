variable "project_id" { type = string }
variable "region" { type = string }
variable "topic_name" { type = string }
variable "push_endpoint" {
  type        = string
  description = "URL run.app del servicio consumidor (ruta incluida)."
}
variable "push_audience" { type = string }
variable "push_service_account" { type = string }
variable "ack_deadline_seconds" {
  type    = number
  default = 60
}
variable "min_backoff" {
  type    = string
  default = "10s"
}
variable "max_backoff" {
  type    = string
  default = "600s"
}
variable "max_delivery_attempts" {
  type    = number
  default = 5
  validation {
    condition     = var.max_delivery_attempts >= 5 && var.max_delivery_attempts <= 100
    error_message = "Pub/Sub admite entre 5 y 100 intentos antes de la DLQ."
  }
}
variable "publisher_members" {
  type    = list(string)
  default = []
}
variable "labels" {
  type    = map(string)
  default = {}
}

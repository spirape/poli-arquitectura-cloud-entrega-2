variable "name" { type = string }
variable "project_id" { type = string }
variable "region" { type = string }
variable "image" { type = string }
variable "service_account" { type = string }
variable "function_target" { type = string }
variable "ingress" {
  type    = string
  default = "INGRESS_TRAFFIC_INTERNAL_ONLY"
}
variable "min_instances" {
  type    = number
  default = 0
}
variable "max_instances" {
  type    = number
  default = 5
}
variable "concurrency" {
  type    = number
  default = 10
}
variable "timeout_seconds" {
  type    = number
  default = 30
}
variable "cpu" {
  type    = string
  default = "1"
}
variable "memory" {
  type    = string
  default = "512Mi"
}
variable "vpc_egress" {
  type = object({
    network    = string
    subnetwork = string
    egress     = string
  })
  default = null
}
variable "env" {
  type    = map(string)
  default = {}
}
variable "secret_env" {
  type        = map(string)
  default     = {}
  description = "Nombre de variable => id del secreto en Secret Manager."
}
variable "invokers" {
  type    = list(string)
  default = []
}
variable "invoker_iam_disabled" {
  type    = bool
  default = false
}
variable "deletion_protection" {
  type    = bool
  default = true
}
variable "labels" {
  type    = map(string)
  default = {}
}

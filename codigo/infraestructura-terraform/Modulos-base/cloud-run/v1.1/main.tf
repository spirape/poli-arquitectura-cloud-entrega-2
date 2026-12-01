# Módulo base cloud-run v1.1: agrega a v1.0 lo que necesitan las funciones
# (concurrencia, timeout, FUNCTION_TARGET, invocadores por IAM y la opción de
# desactivar el chequeo IAM cuando la autenticación es de aplicación).
# v1.0 sigue intacta: las plantillas que la usan no cambian.

resource "google_cloud_run_v2_service" "this" {
  name                = var.name
  project             = var.project_id
  location            = var.region
  ingress             = var.ingress
  deletion_protection = var.deletion_protection
  labels              = var.labels

  # Solo para servicios cuya autenticación la hace el código (HMAC) y cuyo
  # ingress es interno: evita tener que dar run.invoker a allUsers, algo que la
  # política de organización (iam.allowedPolicyMemberDomains) bloquea.
  invoker_iam_disabled = var.invoker_iam_disabled

  template {
    service_account                  = var.service_account
    timeout                          = "${var.timeout_seconds}s"
    max_instance_request_concurrency = var.concurrency

    scaling {
      min_instance_count = var.min_instances
      max_instance_count = var.max_instances # techo duro: protege Cloud SQL y la API de Workspace
    }

    # Direct VPC egress (igual que en v1.0): IP de snet-app, salida por Cloud NAT.
    dynamic "vpc_access" {
      for_each = var.vpc_egress == null ? [] : [var.vpc_egress]
      content {
        egress = vpc_access.value.egress
        network_interfaces {
          network    = vpc_access.value.network
          subnetwork = vpc_access.value.subnetwork
          tags       = ["run"] # las reglas de firewall de salida usan esta etiqueta
        }
      }
    }

    containers {
      image = var.image # tag inmutable o digest, nunca latest

      resources {
        limits            = { cpu = var.cpu, memory = var.memory }
        cpu_idle          = true # CPU solo durante solicitudes (facturación por solicitud)
        startup_cpu_boost = true # más CPU durante el arranque: reduce el cold start
      }

      env {
        name  = "FUNCTION_TARGET"
        value = var.function_target
      }

      dynamic "env" {
        for_each = var.env
        content {
          name  = env.key
          value = env.value
        }
      }

      # Secretos por referencia a Secret Manager; el valor nunca pasa por Terraform.
      dynamic "env" {
        for_each = var.secret_env
        content {
          name = env.key
          value_source {
            secret_key_ref {
              secret  = env.value
              version = "latest" # la rotación se recoge al iniciar cada instancia
            }
          }
        }
      }

      startup_probe {
        tcp_socket {
          port = 8080
        }
        initial_delay_seconds = 0
        period_seconds        = 2
        failure_threshold     = 10
      }
    }
  }

  lifecycle {
    # El pipeline de la aplicación despliega imágenes nuevas; Terraform no las revierte.
    ignore_changes = [template[0].containers[0].image, client, client_version]
  }
}

# Invocadores explícitos (p. ej. la cuenta de la suscripción push o de Scheduler).
resource "google_cloud_run_v2_service_iam_member" "invokers" {
  for_each = toset(var.invokers)
  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_service.this.name
  role     = "roles/run.invoker"
  member   = each.value
}

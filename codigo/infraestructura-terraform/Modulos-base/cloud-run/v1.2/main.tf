# Módulo base cloud-run v1.2 (Entrega 3): igual a v1.1 más lo que necesita la
# entrega progresiva (canary) que hace el pipeline:
#  - Terraform crea el servicio con el 100 % del tráfico en la última revisión,
#    pero NO vuelve a tocar el reparto ni la imagen: los maneja el pipeline
#    (revisiones con etiqueta, 90/10 -> 50/50 -> 100 y rollback).
#  - Los nombres de revisión los genera Cloud Run (sufijo por despliegue).
# v1.1 sigue intacta: las plantillas que la usan no cambian.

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

  # Estado inicial: todo el tráfico a la última revisión. Después lo maneja el pipeline.
  traffic {
    type    = "TRAFFIC_TARGET_ALLOCATION_TYPE_LATEST"
    percent = 100
  }

  lifecycle {
    # El pipeline despliega imágenes y reparte tráfico entre revisiones; Terraform no los revierte.
    ignore_changes = [
      template[0].containers[0].image,
      template[0].revision,
      traffic,
      client,
      client_version,
    ]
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

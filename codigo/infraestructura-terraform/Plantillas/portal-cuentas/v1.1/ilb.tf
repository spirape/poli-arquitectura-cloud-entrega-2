# Cambio sobre v1.0: el balanceador interno (10.20.0.10) ya no apunta al
# servicio "API de aprovisionamiento", sino a la función de ingesta. La IP, el
# certificado y la ruta por la VPN no cambian, así que el sistema académico
# solo cambia el formato de la solicitud (firma HMAC), no el destino.

resource "google_compute_region_network_endpoint_group" "neg_ingesta" {
  name                  = "neg-fn-ingesta-${var.ambiente}"
  project               = var.project_id
  region                = var.region
  network_endpoint_type = "SERVERLESS"
  cloud_run {
    service = module.fn_ingesta.name
  }
}

# Política regional de Cloud Armor para el balanceador interno: límite de tasa
# por IP de origen (primera capa; la segunda es el contador en Redis).
resource "google_compute_region_security_policy" "api_novedades" {
  name    = "armor-api-novedades-${var.ambiente}"
  project = var.project_id
  region  = var.region
  type    = "CLOUD_ARMOR"
}

resource "google_compute_region_security_policy_rule" "throttle_onprem" {
  project         = var.project_id
  region          = var.region
  security_policy = google_compute_region_security_policy.api_novedades.name
  priority        = 1000
  description     = "Sistema académico: hasta 600 solicitudes/min por IP; el exceso recibe 429"
  action          = "throttle"
  match {
    versioned_expr = "SRC_IPS_V1"
    config {
      src_ip_ranges = [var.cidr_onprem] # 192.168.10.0/24
    }
  }
  rate_limit_options {
    conform_action = "allow"
    exceed_action  = "deny(429)"
    enforce_on_key = "IP"
    rate_limit_threshold {
      count        = 600
      interval_sec = 60
    }
  }
}

resource "google_compute_region_security_policy_rule" "deny_resto" {
  project         = var.project_id
  region          = var.region
  security_policy = google_compute_region_security_policy.api_novedades.name
  priority        = 2000
  description     = "Cualquier otro origen dentro de la VPC: denegado"
  action          = "deny(403)"
  match {
    versioned_expr = "SRC_IPS_V1"
    config {
      src_ip_ranges = ["*"]
    }
  }
}

module "ilb" {
  source     = "./modules/internal-load-balancer-v1.0" # mismo módulo de la Entrega 1
  name       = "ilb-api-${local.prefijo}"
  project_id = var.project_id
  region     = var.region
  network    = module.vpc.self_link
  subnetwork = module.snet_app.self_link
  ip_address = var.ilb_ip # 10.20.0.10, sin cambio
  # Antes: neg de la API de aprovisionamiento. Ahora: la función de ingesta.
  serverless_neg  = google_compute_region_network_endpoint_group.neg_ingesta.id
  security_policy = google_compute_region_security_policy.api_novedades.self_link
  certificate     = var.certificado_ilb
}

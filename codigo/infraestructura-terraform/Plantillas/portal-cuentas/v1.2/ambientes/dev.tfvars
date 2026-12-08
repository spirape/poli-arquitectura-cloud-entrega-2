# --- Valores de la Entrega 1 (sin cambios) ---
project_id = "pagina-gws-dev" # qa: pagina-gws-qa · prod: pagina-gws-prod
prefijo    = "pagina-gws"
ambiente   = "dev" # "qa" · "prod"
region     = "us-east1"
# ... cidr_app, psa_address, sql_tier, redis_tier, run_min/max_instancias ...

# Secretos que crea el módulo secret-manager (solo el contenedor, sin valor).
secretos = [
  "db-app-password", "mail-api-key", "vpn-psk",                                             # Entrega 1
  "hmac-academico-actual", "hmac-academico-anterior", "db-novedades-password", "sal-huella" # Entrega 2
]

# --- Nuevos en v1.1 ---
version_funciones     = "3f9c2a1" # lo actualiza el pipeline de la app
fn_ingesta_min        = 0         # prod: 1 (sin cold start en horario de oficina)
fn_aprovisionador_max = 3         # prod: 5 (ver análisis de cuotas de Workspace)
email_alertas         = "ti-alertas@polinatacion.test.co"
cidr_onprem           = "192.168.10.0/24"
workspace_simulado    = false # true solo durante la prueba de carga (E9); prod: siempre false

# --- Nuevos en v1.2 (Entrega 3) ---
repositorio_github = "spirape/poli-arquitectura-cloud-entrega-2"

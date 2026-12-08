# =============================================================================
# Plantilla portal-cuentas v1.2 · entrega continua (Entrega 3).
# El pipeline de GitHub Actions se autentica con WIF (sin llaves) y despliega
# las funciones con canary. Ver .github/workflows/ y codigo/scripts/canary/.
# =============================================================================
module "wif_github" {
  source              = "./modules/wif-github-v1.0"
  project_id          = var.project_id
  region              = var.region
  repositorio         = var.repositorio_github
  artifact_repository = "funciones"
  runtime_service_accounts = [
    google_service_account.fn_ingesta.email,
    module.iam.sa_emails["workspace"],
  ]
}

output "wif_provider" { value = module.wif_github.provider_name }
output "wif_service_account" { value = module.wif_github.service_account_email }

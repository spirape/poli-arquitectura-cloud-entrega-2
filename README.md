# Portal de cuentas · flujo serverless de novedades (proyecto integrador)

Proyecto académico (Construcción de Software Cloud). Caso ficticio: escuela de
natación `polinatacion.test.co`. Todos los datos del repositorio son de prueba.

| Entrega | Qué agrega | Dónde |
|---|---|---|
| 1 | Diseño de la arquitectura e IaC (módulos base y plantillas por ambiente) | documento de la Entrega 1 |
| 2 | Flujo serverless y orientado a eventos (Cloud Run, Pub/Sub, DLQ, Cloud SQL) | `codigo/` (ver `codigo/README.md`) |
| 3 | Entrega continua, canary con rollback automático, SLO y DevSecOps | `.github/`, `politicas/`, `codigo/scripts/canary/`, `codigo/scripts/resiliencia/`, módulos v1.2 |

## Entrega 3 en el repositorio

- **CI** (`.github/workflows/ci.yml`): pytest, `terraform fmt`/`validate`,
  pip-audit, Trivy (dependencias, secretos, IaC, imagen), gitleaks sobre todo el
  historial y políticas como código con conftest/OPA (`politicas/terraform`).
- **CD** (`.github/workflows/cd.yml`): autenticación por Workload Identity
  Federation (sin llaves), build único y despliegue por digest, canary de la
  ingesta 10 % → 50 % → 100 % con análisis de métricas de Cloud Monitoring y
  rollback automático (`codigo/scripts/canary/`). Ejecución manual con
  `falla_simulada` para probar el rollback con una revisión defectuosa.
- **Build reproducible**: imagen base fijada por digest y dependencias exactas
  con hash (`requirements.lock`); Dependabot propone actualizaciones.
- **Terraform**: `cloud-run/v1.2` (el pipeline maneja tráfico e imagen),
  `wif-github/v1.0`, `slo-avanzado/v1.0` (SLO de latencia, alertas de burn rate,
  panel p50/p95/p99 por revisión) y la plantilla `portal-cuentas/v1.2`.
- **Resiliencia**: `codigo/scripts/resiliencia/` simula la caída del enlace con
  el centro de datos y un emisor con cola local que reintenta sin perder ni
  duplicar novedades.

Ningún secreto vive en el repositorio: los valores están en Secret Manager y el
pipeline no usa llaves de cuenta de servicio.

# Código de la Entrega 2 — flujo serverless de novedades

Estructura pensada como los repositorios reales del proyecto (ver documento, secciones 1.5 y 1.6):

```
codigo/
├── funciones-novedades/          # repositorio de la aplicación (Python 3.12, Functions Framework)
│   ├── main.py                   # recibir_novedad · procesar_novedad · barrer_pendientes
│   ├── seguridad.py              # firma HMAC-SHA256 con ventana de 5 min y rotación
│   ├── modelo.py                 # contrato del evento "novedad" v1 y validación
│   ├── repositorio.py            # Cloud SQL: idempotencia (ON CONFLICT) y lease
│   ├── publicador.py             # Pub/Sub, patrón claim check
│   ├── workspace.py              # Admin SDK Directory API, operaciones idempotentes
│   ├── limitador.py              # límite de tasa por cliente en Memorystore
│   ├── registro.py               # logs JSON para Cloud Logging, sin datos personales
│   ├── errores.py                # transitorio (reintentar) vs permanente (no reintentar)
│   ├── esquema.sql               # tabla novedad + permisos mínimos en la base
│   ├── Dockerfile  requirements.txt  .gitlab-ci.yml
│   └── tests/                    # pruebas unitarias locales (sin GCP)
├── infraestructura-terraform/    # se suma al repositorio de la Entrega 1
│   ├── Modulos-base/
│   │   ├── cloud-run/v1.1/       # v1.0 queda intacta
│   │   ├── pubsub-eventos/v1.0/
│   │   ├── cloud-scheduler/v1.0/
│   │   └── monitoreo-eventos/v1.0/
│   └── Plantillas/portal-cuentas/v1.1/   # eventos.tf, ilb.tf, variables-eventos.tf, ambientes/dev.tfvars
└── scripts/                      # enviar_novedad.sh, carga_temporada.py, reprocesar_dlq.sh
```

Entrega 3: ver el `README.md` de la raíz (pipeline, canary y políticas).

Estado de la Entrega 2 (1-dic-2026): Verificaciones hechas localmente:

- `python -m pytest -v tests` → 9 pruebas aprobadas (Python 3.13 local, sin GCP).
- `terraform validate` de los cuatro módulos y de la plantilla v1.1 (con sustitutos de los
  módulos de la Entrega 1), proveedor hashicorp/google 6.50.0.

Para desplegar en dev (cuando haya consola): publicar la imagen (`.gitlab-ci.yml`), cargar los valores
de los secretos `hmac-academico-actual`, `hmac-academico-anterior` y `db-novedades-password`, aplicar
`esquema.sql` y luego `terraform plan/apply` con `ambientes/dev.tfvars`.

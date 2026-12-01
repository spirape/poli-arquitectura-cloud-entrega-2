-- Esquema de la bandeja de novedades en la instancia Cloud SQL (PostgreSQL 15)
-- existente de la Entrega 1. Se aplica con la herramienta de migraciones del
-- repositorio de la aplicación, no con Terraform (Terraform no gestiona datos).

-- Estados posibles de una novedad (máquina de estados del flujo):
--   RECIBIDA   -> guardada por fn-ingesta; aún no confirmada en Pub/Sub
--   PUBLICADA  -> el evento está en el tema novedades-academicas
--   EN_PROCESO -> una instancia de fn-aprovisionador la tomó (con bloqueo temporal)
--   COMPLETADA -> la cuenta quedó creada, movida o suspendida en Workspace
--   FALLIDA    -> error permanente (datos o permisos); requiere revisión humana
--   DESCARTADA -> llegó después de una novedad más reciente de la misma persona
CREATE TABLE IF NOT EXISTS novedad (
    id_novedad          uuid        PRIMARY KEY,           -- llave de idempotencia
    tipo                text        NOT NULL CHECK (tipo IN ('ALTA','CAMBIO_SEDE','RETIRO')),
    huella_documento    text        NOT NULL,              -- hash, para buscar sin exponer el documento
    payload             jsonb       NOT NULL,              -- datos completos (claim check)
    fecha_novedad       timestamptz NOT NULL,
    estado              text        NOT NULL DEFAULT 'RECIBIDA'
                        CHECK (estado IN ('RECIBIDA','PUBLICADA','EN_PROCESO',
                                          'COMPLETADA','FALLIDA','DESCARTADA')),
    intentos            integer     NOT NULL DEFAULT 0,
    bloqueo_hasta       timestamptz,                       -- lease de EN_PROCESO
    id_mensaje_pubsub   text,
    correo_corporativo  text,
    ultimo_error        text,
    creada_en           timestamptz NOT NULL DEFAULT now(),
    actualizada_en      timestamptz NOT NULL DEFAULT now()
);

-- El barrido busca RECIBIDA antiguas; el aprovisionador busca la última novedad de la persona.
CREATE INDEX IF NOT EXISTS ix_novedad_estado   ON novedad (estado, creada_en);
CREATE INDEX IF NOT EXISTS ix_novedad_persona  ON novedad (huella_documento, fecha_novedad DESC);

-- Mínimo privilegio también dentro de la base: el usuario de las funciones solo
-- puede leer y escribir la bandeja y agregar filas al registro de trámites.
CREATE ROLE app_novedades LOGIN;   -- la contraseña se fija aparte y vive en Secret Manager
GRANT SELECT, INSERT, UPDATE ON novedad TO app_novedades;
GRANT INSERT ON tramite TO app_novedades;   -- tabla de trámites existente (Entrega 1)

"""Acceso a Cloud SQL (PostgreSQL 15) por IP privada.

La idempotencia se apoya en la base de datos, no en la memoria de la función:
las instancias de Cloud Run son efímeras y pueden ser varias a la vez.

- ``registrar`` usa ``INSERT ... ON CONFLICT DO NOTHING``: dos envíos de la
  misma novedad producen una sola fila.
- ``tomar`` es un UPDATE condicional atómico (patrón *lease*): aunque Pub/Sub
  entregue el mismo mensaje dos veces en paralelo, solo una instancia lo toma.
"""
import json
import os

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
import psycopg

from errores import ErrorTransitorio

ESTADOS_FINALES = {"COMPLETADA", "FALLIDA", "DESCARTADA"}
_pool: ConnectionPool | None = None


def _conexiones() -> ConnectionPool:
    """Pool perezoso y pequeño: max_size x max_instances debe caber en el límite
    de conexiones de Cloud SQL (ver sección de escalabilidad)."""
    global _pool
    if _pool is None:
        _pool = ConnectionPool(
            conninfo=(f"host={os.environ['DB_HOST']} dbname={os.getenv('DB_NAME', 'portal')} "
                      f"user={os.getenv('DB_USER', 'app_novedades')} password={os.environ['DB_PASSWORD']} "
                      "sslmode=require connect_timeout=5"),         # Cloud SQL exige TLS
            min_size=0, max_size=int(os.getenv("DB_POOL_MAX", "2")),
            kwargs={"row_factory": dict_row, "autocommit": True}, open=True)
    return _pool


def _ejecutar(sql: str, params: tuple, una: bool = True):
    try:
        with _conexiones().connection(timeout=5) as con:
            cur = con.execute(sql, params)
            if cur.description is None:
                return None
            return cur.fetchone() if una else cur.fetchall()
    except (psycopg.OperationalError, TimeoutError) as e:
        # Base no disponible, conexión agotada o failover: se puede reintentar.
        raise ErrorTransitorio(f"base_de_datos: {e.__class__.__name__}") from e


def registrar(nov, huella: str) -> tuple[str, bool]:
    """Guarda la novedad si es nueva. Devuelve (estado, es_nueva)."""
    fila = _ejecutar(
        """INSERT INTO novedad (id_novedad, tipo, huella_documento, payload, fecha_novedad)
           VALUES (%s, %s, %s, %s, %s)
           ON CONFLICT (id_novedad) DO NOTHING
           RETURNING estado""",
        (nov.id_novedad, nov.tipo, huella, json.dumps(nov.a_dict()), nov.fecha_novedad))
    if fila:
        return fila["estado"], True
    existente = _ejecutar("SELECT estado FROM novedad WHERE id_novedad = %s", (nov.id_novedad,))
    return existente["estado"], False


def marcar_publicada(id_novedad: str, id_mensaje: str) -> None:
    _ejecutar("""UPDATE novedad SET estado = 'PUBLICADA', id_mensaje_pubsub = %s, actualizada_en = now()
                 WHERE id_novedad = %s AND estado = 'RECIBIDA'""", (id_mensaje, id_novedad))


def tomar(id_novedad: str, lease_s: int) -> dict | None:
    """Pasa a EN_PROCESO solo si nadie la tiene o si el bloqueo anterior venció
    (la instancia que la tenía murió). Devuelve la fila o None."""
    return _ejecutar(
        """UPDATE novedad
              SET estado = 'EN_PROCESO', intentos = intentos + 1,
                  bloqueo_hasta = now() + make_interval(secs => %s), actualizada_en = now()
            WHERE id_novedad = %s
              AND (estado IN ('RECIBIDA', 'PUBLICADA')
                   OR (estado = 'EN_PROCESO' AND bloqueo_hasta < now()))
        RETURNING payload, intentos, huella_documento, fecha_novedad, creada_en""",
        (lease_s, id_novedad))


def estado(id_novedad: str) -> str | None:
    fila = _ejecutar("SELECT estado FROM novedad WHERE id_novedad = %s", (id_novedad,))
    return fila["estado"] if fila else None


def hay_novedad_posterior(huella: str, fecha_novedad, id_novedad: str) -> bool:
    """Orden por persona: si ya se completó una novedad más reciente, esta es obsoleta
    (p. ej. un ALTA reintentado que llega después del RETIRO)."""
    fila = _ejecutar(
        """SELECT 1 AS hay FROM novedad
            WHERE huella_documento = %s AND fecha_novedad > %s
              AND estado = 'COMPLETADA' AND id_novedad <> %s LIMIT 1""",
        (huella, fecha_novedad, id_novedad))
    return bool(fila)


def correo_de(huella: str) -> str | None:
    """Correo corporativo asignado en el ALTA de la persona (puede tener sufijo)."""
    fila = _ejecutar(
        """SELECT correo_corporativo FROM novedad
            WHERE huella_documento = %s AND tipo = 'ALTA' AND estado = 'COMPLETADA'
            ORDER BY fecha_novedad DESC LIMIT 1""", (huella,))
    return fila["correo_corporativo"] if fila else None


def finalizar(id_novedad: str, nuevo_estado: str, correo: str | None = None,
              error: str | None = None) -> None:
    """Cierra la novedad y deja el trámite en la tabla existente (RF5) en una transacción."""
    try:
        with _conexiones().connection(timeout=5) as con, con.transaction():
            con.execute("""UPDATE novedad SET estado = %s, correo_corporativo = %s, ultimo_error = %s,
                                  bloqueo_hasta = NULL, actualizada_en = now()
                            WHERE id_novedad = %s""", (nuevo_estado, correo, error, id_novedad))
            con.execute("""INSERT INTO tramite (tipo, origen, resultado, id_referencia)
                           SELECT tipo, 'sistema-academico', %s, id_novedad FROM novedad
                            WHERE id_novedad = %s""", (nuevo_estado, id_novedad))
    except (psycopg.OperationalError, TimeoutError) as e:
        raise ErrorTransitorio(f"base_de_datos: {e.__class__.__name__}") from e


def liberar(id_novedad: str, error: str) -> None:
    """Error transitorio: suelta el bloqueo para que la próxima entrega la tome."""
    _ejecutar("""UPDATE novedad SET estado = 'PUBLICADA', bloqueo_hasta = NULL, ultimo_error = %s,
                        actualizada_en = now()
                  WHERE id_novedad = %s AND estado = 'EN_PROCESO'""", (error[:500], id_novedad))


def pendientes_sin_publicar(antiguedad_s: int, limite: int) -> list[dict]:
    """Bandeja de salida (outbox): RECIBIDA que no alcanzaron a publicarse."""
    return _ejecutar(
        """SELECT id_novedad::text AS id_novedad, tipo FROM novedad
            WHERE estado = 'RECIBIDA' AND creada_en < now() - make_interval(secs => %s)
            ORDER BY creada_en LIMIT %s""", (antiguedad_s, limite), una=False) or []

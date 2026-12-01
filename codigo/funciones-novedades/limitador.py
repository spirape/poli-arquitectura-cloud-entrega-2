"""Límite de tasa por cliente (ventana fija de 60 s) en Memorystore (Redis).

Es la segunda capa: la primera es la política de Cloud Armor del balanceador
interno. Si Redis no responde, se permite la solicitud (fail-open) y se deja un
log de advertencia: el límite protege contra un cliente que se comporta mal,
no es una cuota de negocio, y Cloud Armor y max_instances siguen acotando.
"""
import os
import time

import redis

from registro import log

LIMITE_POR_MINUTO = int(os.getenv("LIMITE_POR_MINUTO", "300"))
_redis: redis.Redis | None = None


def permitir(cliente: str) -> tuple[bool, int]:
    """Devuelve (permitida, segundos_para_reintentar)."""
    global _redis
    if not os.getenv("REDIS_HOST"):
        return True, 0
    _redis = _redis or redis.Redis(host=os.environ["REDIS_HOST"], port=6379,
                                   socket_timeout=0.3, socket_connect_timeout=0.3)
    ventana = int(time.time() // 60)
    clave = f"rl:novedades:{cliente}:{ventana}"
    try:
        tuberia = _redis.pipeline()
        tuberia.incr(clave)
        tuberia.expire(clave, 120)
        cuenta, _ = tuberia.execute()
    except redis.RedisError as e:
        log("WARNING", "limite.no_disponible", "Redis no responde; se permite la solicitud",
            error=e.__class__.__name__)
        return True, 0
    if cuenta > LIMITE_POR_MINUTO:
        return False, 60 - int(time.time() % 60)
    return True, 0

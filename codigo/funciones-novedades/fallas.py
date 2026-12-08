"""Inyección de fallas controlada, solo para probar el canary (Entrega 3).

Una revisión de Cloud Run se despliega con la variable ``FALLA_SIMULADA`` para
comprobar que el pipeline detecta una versión defectuosa y hace rollback solo:

    FALLA_SIMULADA=error:0.3      # 30 % de las solicitudes responden 503
    FALLA_SIMULADA=latencia:1500  # cada solicitud tarda 1,5 s más

Sin la variable (lo normal, y siempre en prod) no hace nada. La política como
código del repositorio impide declarar ``FALLA_SIMULADA`` en Terraform: solo
el pipeline la usa, de forma explícita, en el despliegue de prueba.
"""
import os
import random
import time


def configuracion() -> tuple[str, float] | None:
    valor = (os.getenv("FALLA_SIMULADA") or "").strip()
    if not valor:
        return None
    tipo, _, parametro = valor.partition(":")
    try:
        return tipo, float(parametro)
    except ValueError:
        return None


def aplicar(aleatorio=random.random, dormir=time.sleep) -> bool:
    """Devuelve True si esta solicitud debe fallar con 503."""
    conf = configuracion()
    if conf is None:
        return False
    tipo, parametro = conf
    if tipo == "latencia":
        dormir(parametro / 1000)
        return False
    if tipo == "error":
        return aleatorio() < parametro
    return False

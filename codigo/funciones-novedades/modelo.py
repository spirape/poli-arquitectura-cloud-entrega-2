"""Contrato del evento ``novedad`` (versión 1 del esquema).

Una novedad es un hecho que ya ocurrió en el sistema académico: una persona
ingresó (ALTA), cambió de sede (CAMBIO_SEDE) o se retiró (RETIRO). El
``id_novedad`` lo genera el sistema académico y es la llave de idempotencia.
"""
from dataclasses import dataclass, asdict
from datetime import datetime
import re
import uuid

from errores import ErrorPermanente

TIPOS = {"ALTA", "CAMBIO_SEDE", "RETIRO"}
SEDES = {f"sede-{n:02d}" for n in range(1, 9)}      # las ocho sedes de la escuela
TIPOS_INTEGRANTE = {"instructor", "salvavidas", "administrativo", "alumno-alto-rendimiento"}
CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", re.I)
VERSION_ESQUEMA = "1"


@dataclass(frozen=True)
class Novedad:
    id_novedad: str
    tipo: str
    documento: str
    nombres: str
    apellidos: str
    correo_personal: str
    sede: str
    tipo_integrante: str
    fecha_novedad: str          # ISO 8601 con zona; ordena novedades de una misma persona

    @staticmethod
    def desde_dict(d: dict) -> "Novedad":
        """Valida el cuerpo recibido. Cualquier error es permanente (HTTP 400)."""
        faltan = [c for c in Novedad.__dataclass_fields__ if not d.get(c)]
        if faltan:
            raise ErrorPermanente("campos_faltantes", ",".join(faltan))
        try:
            uuid.UUID(str(d["id_novedad"]))
            datetime.fromisoformat(str(d["fecha_novedad"]))
        except ValueError as e:
            raise ErrorPermanente("formato_invalido", str(e)) from e
        if d["tipo"] not in TIPOS:
            raise ErrorPermanente("tipo_invalido", d["tipo"])
        if d["sede"] not in SEDES or d["tipo_integrante"] not in TIPOS_INTEGRANTE:
            raise ErrorPermanente("catalogo_invalido", f'{d["sede"]}/{d["tipo_integrante"]}')
        if not CORREO.match(d["correo_personal"]):
            raise ErrorPermanente("correo_invalido", "correo_personal")
        return Novedad(**{c: str(d[c]).strip() for c in Novedad.__dataclass_fields__})

    def unidad_organizativa(self) -> str:
        """OU de Workspace: /Integrantes/<sede>/<tipo>. Se crean una vez, fuera del flujo."""
        return f"/Integrantes/{self.sede}/{self.tipo_integrante}"

    def a_dict(self) -> dict:
        return asdict(self)

import base64
import json
import time
import uuid

import flask
import pytest

import main
import seguridad
from errores import ErrorPermanente, ErrorTransitorio

app = flask.Flask(__name__)


def novedad(**cambios):
    base = {"id_novedad": str(uuid.uuid4()), "tipo": "ALTA", "documento": "1012345678",
            "nombres": "María José", "apellidos": "Peña Ruiz", "correo_personal": "mj@example.com",
            "sede": "sede-03", "tipo_integrante": "instructor",
            "fecha_novedad": "2026-12-01T08:00:00-05:00"}
    base.update(cambios)
    return base


class RepoFalso:
    """Imita la tabla novedad con las mismas reglas de estado que el SQL real."""
    ESTADOS_FINALES = {"COMPLETADA", "FALLIDA", "DESCARTADA"}

    def __init__(self):
        self.filas = {}

    def registrar(self, nov, huella):
        if nov.id_novedad in self.filas:
            return self.filas[nov.id_novedad]["estado"], False
        self.filas[nov.id_novedad] = {"estado": "RECIBIDA", "payload": nov.a_dict(), "intentos": 0,
                                      "huella_documento": huella, "fecha_novedad": nov.fecha_novedad,
                                      "tipo": nov.tipo, "correo": None}
        return "RECIBIDA", True

    def marcar_publicada(self, i, m):
        if self.filas[i]["estado"] == "RECIBIDA":
            self.filas[i]["estado"] = "PUBLICADA"

    def tomar(self, i, lease):
        f = self.filas.get(i)
        if f and f["estado"] in ("RECIBIDA", "PUBLICADA"):
            f["estado"] = "EN_PROCESO"
            f["intentos"] += 1
            return f
        return None

    def estado(self, i):
        return self.filas[i]["estado"] if i in self.filas else None

    def hay_novedad_posterior(self, h, fecha, i):
        return any(f["huella_documento"] == h and f["fecha_novedad"] > fecha and f["estado"] == "COMPLETADA"
                   for k, f in self.filas.items() if k != i)

    def correo_de(self, h):
        return next((f["correo"] for f in self.filas.values()
                     if f["huella_documento"] == h and f["tipo"] == "ALTA" and f["correo"]), None)

    def finalizar(self, i, estado, correo=None, error=None):
        self.filas[i].update(estado=estado, correo=correo, error=error)

    def liberar(self, i, error):
        self.filas[i]["estado"] = "PUBLICADA"

    def pendientes_sin_publicar(self, antiguedad_s, limite):
        return [{"id_novedad": k, "tipo": f["tipo"]} for k, f in self.filas.items() if f["estado"] == "RECIBIDA"]


@pytest.fixture
def entorno(monkeypatch):
    repo = RepoFalso()
    publicados, llamadas = [], []
    monkeypatch.setattr(main, "repo", repo)
    monkeypatch.setattr(main.publicador, "publicar",
                        lambda i, t, traza=None: publicados.append(i) or f"m-{len(publicados)}")
    monkeypatch.setattr(main.limitador, "permitir", lambda c: (True, 0))

    def crear(nov, h):
        llamadas.append(("crear", nov.id_novedad))
        return "mariajose.pena@polinatacion.test.co"

    monkeypatch.setattr(main.workspace, "crear", crear)
    monkeypatch.setattr(main.workspace, "actualizar", lambda c, b: llamadas.append(("actualizar", c, b)))
    return repo, publicados, llamadas


def post_firmado(cuerpo: dict, secreto=b"secreto-de-prueba", fecha=None):
    datos = json.dumps(cuerpo).encode()
    fecha = fecha or str(int(time.time()))
    cab = {"X-Poli-Cliente": "sistema-academico", "X-Poli-Fecha": fecha,
           "X-Poli-Firma": seguridad.firmar(secreto, fecha, datos), "Content-Type": "application/json"}
    with app.test_request_context("/v1/novedades", method="POST", data=datos, headers=cab):
        return main.recibir_novedad(flask.request)


def push(id_novedad, intento=1, atributos=None):
    sobre = {"message": {"data": base64.b64encode(json.dumps({"id_novedad": id_novedad}).encode()).decode(),
                         "messageId": "1", "attributes": atributos or {}}, "deliveryAttempt": intento}
    with app.test_request_context("/", method="POST", json=sobre):
        return main.procesar_novedad(flask.request)


def test_firma_invalida_responde_401(entorno):
    _, estado, _ = post_firmado(novedad(), secreto=b"otro")
    assert estado == 401


def test_firma_vencida_responde_401(entorno):
    _, estado, _ = post_firmado(novedad(), fecha=str(int(time.time()) - 3600))
    assert estado == 401


def test_validacion_responde_400(entorno):
    _, estado, _ = post_firmado(novedad(sede="sede-99"))
    assert estado == 400


def test_ingesta_idempotente_publica_una_sola_vez(entorno):
    repo, publicados, _ = entorno
    n = novedad()
    assert post_firmado(n)[1] == 202
    cuerpo, estado, _ = post_firmado(n)            # reenvío del sistema académico
    assert estado == 200 and json.loads(cuerpo)["duplicada"] is True
    assert publicados == [n["id_novedad"]]


def test_entrega_duplicada_no_repite_el_alta(entorno):
    repo, _, llamadas = entorno
    n = novedad()
    post_firmado(n)
    assert push(n["id_novedad"])[1] == 204
    assert push(n["id_novedad"], intento=2)[1] == 204   # Pub/Sub entrega al menos una vez
    assert [c for c in llamadas if c[0] == "crear"] == [("crear", n["id_novedad"])]
    assert repo.estado(n["id_novedad"]) == "COMPLETADA"


def test_error_transitorio_hace_nack_y_luego_completa(entorno, monkeypatch):
    repo, _, _ = entorno
    n = novedad()
    post_firmado(n)
    original = main.workspace.crear
    monkeypatch.setattr(main.workspace, "crear", lambda *a: (_ for _ in ()).throw(ErrorTransitorio("workspace_503")))
    assert push(n["id_novedad"])[1] == 503            # Pub/Sub reintentará con backoff
    assert repo.estado(n["id_novedad"]) == "PUBLICADA"
    monkeypatch.setattr(main.workspace, "crear", original)
    assert push(n["id_novedad"], intento=2)[1] == 204
    assert repo.estado(n["id_novedad"]) == "COMPLETADA"


def test_error_permanente_hace_ack_y_marca_fallida(entorno, monkeypatch):
    repo, _, _ = entorno
    n = novedad()
    post_firmado(n)
    monkeypatch.setattr(main.workspace, "crear",
                        lambda *a: (_ for _ in ()).throw(ErrorPermanente("workspace_403", "forbidden")))
    assert push(n["id_novedad"])[1] == 204
    assert repo.estado(n["id_novedad"]) == "FALLIDA"


def test_retiro_usa_el_correo_del_alta_y_alta_tardia_se_descarta(entorno):
    repo, _, llamadas = entorno
    alta = novedad(fecha_novedad="2026-12-01T08:00:00-05:00")
    retiro = novedad(tipo="RETIRO", fecha_novedad="2026-12-02T08:00:00-05:00")
    post_firmado(alta); post_firmado(retiro)
    push(alta["id_novedad"]); push(retiro["id_novedad"])
    assert ("actualizar", "mariajose.pena@polinatacion.test.co", {"suspended": True}) in llamadas
    alta_vieja = novedad(fecha_novedad="2026-11-30T08:00:00-05:00")   # llega tarde
    post_firmado(alta_vieja)
    assert push(alta_vieja["id_novedad"])[1] == 204
    assert repo.estado(alta_vieja["id_novedad"]) == "DESCARTADA"


def test_barrido_publica_las_que_quedaron_recibidas(entorno, monkeypatch):
    repo, publicados, _ = entorno
    n = novedad()
    monkeypatch.setattr(main.publicador, "publicar", lambda i, t, traza=None: (_ for _ in ()).throw(ErrorTransitorio("pubsub")))
    assert post_firmado(n)[1] == 202                  # aceptada aunque Pub/Sub falló
    assert repo.estado(n["id_novedad"]) == "RECIBIDA"
    monkeypatch.setattr(main.publicador, "publicar", lambda i, t: publicados.append(i) or "m-1")
    with app.test_request_context("/", method="POST"):
        main.barrer_pendientes(flask.request)
    assert repo.estado(n["id_novedad"]) == "PUBLICADA"


# --- Entrega 3 ------------------------------------------------------------------
def test_sin_falla_simulada_responde_normal(entorno, monkeypatch):
    monkeypatch.delenv("FALLA_SIMULADA", raising=False)
    assert post_firmado(novedad())[1] == 202


def test_falla_simulada_de_error_responde_503(entorno, monkeypatch):
    monkeypatch.setenv("FALLA_SIMULADA", "error:1.0")
    _, publicados, _ = entorno
    assert post_firmado(novedad())[1] == 503
    assert publicados == []                            # la versión defectuosa no publica nada


def test_falla_simulada_de_latencia_solo_demora(entorno, monkeypatch):
    esperas = []
    monkeypatch.setenv("FALLA_SIMULADA", "latencia:1500")
    assert main.fallas.aplicar(dormir=esperas.append) is False
    assert esperas == [1.5]


def test_falla_simulada_mal_escrita_se_ignora(monkeypatch):
    monkeypatch.setenv("FALLA_SIMULADA", "error:mucho")
    assert main.fallas.aplicar() is False


def test_la_traza_de_la_ingesta_viaja_al_aprovisionador(entorno, monkeypatch, capsys):
    n = novedad()
    post_firmado(n)
    traza = "projects/pagina-gws-dev/traces/abc123"
    assert push(n["id_novedad"], atributos={"traza": traza})[1] == 204
    lineas = [json.loads(l) for l in capsys.readouterr().out.splitlines() if l.startswith("{")]
    completada = [l for l in lineas if l["evento"] == "novedad.completada"][-1]
    assert completada["logging.googleapis.com/trace"] == traza

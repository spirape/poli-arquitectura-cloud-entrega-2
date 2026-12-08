"""Pruebas de la lógica de guardrails (sin GCP)."""
import argparse
import importlib.util
import os

spec = importlib.util.spec_from_file_location(
    "analizar_canary", os.path.join(os.path.dirname(__file__), "analizar_canary.py"))
ac = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ac)
A = argparse.Namespace(min_solicitudes=30, max_tasa_5xx=0.01, factor_p95=1.5, p95_absoluto_ms=1000)


def test_aprueba_canary_sana():
    assert ac.evaluar({"v2": {"2xx": 100}}, {"v1": 100, "v2": 110}, "v2", "v1", A)[0] == 0


def test_reprueba_por_5xx():
    codigo, razones = ac.evaluar({"v2": {"2xx": 70, "5xx": 30}}, {"v1": 100, "v2": 100}, "v2", "v1", A)
    assert codigo == 1 and "5xx" in razones[0]


def test_reprueba_por_latencia_relativa():
    assert ac.evaluar({"v2": {"2xx": 100}}, {"v1": 100, "v2": 400}, "v2", "v1", A)[0] == 1


def test_datos_insuficientes():
    assert ac.evaluar({"v2": {"2xx": 5}}, {}, "v2", "v1", A)[0] == 2

from fastapi.testclient import TestClient

from src.api.app import store
from src.api.app.main import app

cliente = TestClient(app)


def pedir(ruta):
    """hace un GET a la API agregando el prefijo /v1"""
    return cliente.get("/v1" + ruta)


def test_estado():
    respuesta = pedir("/health")
    assert respuesta.json()["status"] == "ok"


def test_regiones():
    regiones = pedir("/regions").json()["data"]
    assert len(regiones) == 1
    assert regiones[0]["id"] == "uy"


def test_actividad_mensual():
    datos = pedir("/regions/uy/activity?from=2023-01-01&to=2023-12-31&agg=month").json()["data"]
    assert len(datos) == 12
    assert datos[0]["period"] == "2023-01"
    assert datos[11]["period"] == "2023-12"


def test_indice_anual_igual_al_pipeline():
    #el indice anual de la API tiene que coincidir con el que calculo la armonizacion
    datos = pedir("/regions/uy/activity?agg=year").json()["data"]
    indice_api = {}
    for fila in datos:
        indice_api[fila["period"]] = fila["index"]

    for anio in store.cargar("uy")["yearly"]:
        #el JSON trae los factores redondeados, por eso se acepta una diferencia chica
        diferencia = abs(indice_api[str(anio["y"])] - anio["harm"])
        assert diferencia <= 1


def test_region_inexistente():
    assert pedir("/regions/xx/activity").status_code == 404


def test_zona_inexistente():
    assert pedir("/regions/uy/activity?zone=nada").status_code == 404


def test_agrupacion_invalida():
    assert pedir("/regions/uy/activity?agg=semana").status_code == 400


def test_fechas_al_reves():
    assert pedir("/regions/uy/activity?from=2024-01-01&to=2023-01-01").status_code == 400

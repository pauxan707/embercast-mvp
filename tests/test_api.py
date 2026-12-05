"""tests de la API sobre una versión publicada armada con datos chicos (no hace falta correr el pipeline)"""
import json
import os
import time
from datetime import date

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from src.api.app import store
from src.api.app.main import app
from src.pipeline.armonizar import armonizar_diario, climatologia, mensual

CAL = {"version": "v1", "dispersion": {"sd_log_anio": 0.1, "cociente_por_anio": {}}, "factor_nacional": {"modis": 2.0, "terra": 8.0},
       "parametros": {"descripcion": "prueba", "modis": ["Terra", "Aqua"], "referencia": ["SNPP"],
                      "inicio_viirs": "2012-01-20", "inicio_aqua": "2002-07-04"},
       "zonas": [{"zona_id": "UY-AR", "k": 2.0, "kT": 8.0}, {"zona_id": "UY-RO", "k": 3.0, "kT": 9.0}],
       "validaciones": {}}


def publicar_version(raiz, version, celdas_por_dia=1):
    """arma releases/<version>/uy/ con lo mismo que deja publicar.py y actualiza actual.json"""
    carpeta = raiz / version / "uy"
    carpeta.mkdir(parents=True)
    filas = []
    for dia in pd.date_range("2022-01-01", "2023-12-31", freq="7D"):
        for j in range(celdas_por_dia):
            filas.append(("UY-AR", dia.date(), "VIIRS", "SNPP", -3050, -5700 + j, 1, 2.0, 2.0, "SP", -123, -229))
    ca = pd.DataFrame(filas, columns=["zona_id", "fecha", "sensor", "satelite", "celda_i", "celda_j", "n_detecciones",
                                      "frp_max", "frp_suma", "producto", "gruesa_i", "gruesa_j"])
    diario = armonizar_diario(ca, CAL, ["UY-AR", "UY-RO"], date(2022, 1, 1), date(2023, 12, 31))
    m = mensual(diario)
    diario.to_parquet(carpeta / "armonizado_diario.parquet")
    m.to_parquet(carpeta / "armonizado_mensual.parquet")
    climatologia(m).to_parquet(carpeta / "climatologia_mensual.parquet")
    ca.to_parquet(carpeta / "celdas_activas.parquet")
    pd.DataFrame([{"fecha": date(2023, 1, 7), "hora_utc": 1700, "lat": -30.495, "lon": -56.995, "sensor": "VIIRS",
                   "satelite": "SNPP", "confianza": "nominal", "frp": 2.0, "estado": "ok"},
                  {"fecha": date(2023, 1, 7), "hora_utc": 1310, "lat": -30.4, "lon": -56.9, "sensor": "MODIS",
                   "satelite": "Aqua", "confianza": "baja", "frp": 5.0, "estado": "baja_confianza"}]).to_parquet(carpeta / "detecciones.parquet")
    (carpeta / "zonas.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"id": z, "nombre": n}, "geometry": None} for z, n in [("UY-AR", "Artigas"), ("UY-RO", "Rocha")]]}))
    (carpeta / "calibracion.json").write_text(json.dumps(CAL))
    (carpeta / "meta.json").write_text(json.dumps({
        "version": version, "region": "uy", "nombre": "Uruguay", "bbox": [-35.25, -30.0, -58.5, -53.0],
        "generado": "2026-12-04T00:00:00+00:00", "desde": "2022-01-01", "hasta": "2023-12-31", "fuente": "NASA FIRMS",
        "satelites": {"SNPP": {"desde": "2022-01-01", "hasta": "2023-12-31", "detecciones_validas": 1}},
        "calibracion": {"version": "v1"}}))
    (raiz / "actual.json").write_text(json.dumps({"uy": {"version": version, "publicada": "x", "hasta": "2023-12-31"}}))
    with open(raiz / "corridas.jsonl", "a") as f:
        f.write(json.dumps({"version": version, "publicada": True}) + "\n")
    return diario


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DIR_RELEASES", tmp_path)
    store._actual.update(mtime=None, datos={})
    publicar_version(tmp_path, "v-prueba-1")
    return TestClient(app)


def pedir(cliente, ruta, **kwargs):
    """hace un GET a la API agregando el prefijo /v1"""
    return cliente.get("/v1" + ruta, **kwargs)


def test_estado(cliente):
    respuesta = pedir(cliente, "/health").json()
    assert respuesta["status"] == "ok"
    assert respuesta["regions"]["uy"]["version"] == "v-prueba-1"


def test_regiones(cliente):
    regiones = pedir(cliente, "/regions").json()["data"]
    assert len(regiones) == 1
    assert regiones[0]["id"] == "uy"
    assert [z["id"] for z in regiones[0]["zones"]] == ["UY-AR", "UY-RO"]


def test_actividad_mensual(cliente):
    datos = pedir(cliente, "/regions/uy/activity?from=2023-01-01&to=2023-12-31&agg=month").json()["data"]
    assert len(datos) == 12
    assert datos[0]["period"] == "2023-01"
    assert datos[11]["period"] == "2023-12"
    assert datos[0]["source"] == "viirs"


def test_indice_anual_igual_al_pipeline(cliente, tmp_path):
    # la api no recalcula nada: lo que devuelve tiene que ser exactamente lo que publicó el pipeline
    diario = pd.read_parquet(tmp_path / "v-prueba-1" / "uy" / "armonizado_diario.parquet")
    esperado = diario.groupby(diario["fecha"].dt.year)["indice"].sum()
    datos = pedir(cliente, "/regions/uy/activity?agg=year").json()["data"]
    assert {int(f["period"]): f["index"] for f in datos} == esperado.to_dict()


def test_actividad_por_zona(cliente):
    datos = pedir(cliente, "/regions/uy/activity?agg=year&zone=UY-RO").json()["data"]
    assert all(f["index"] == 0 for f in datos)  # en los datos de prueba Rocha no tiene fuego


def test_region_inexistente(cliente):
    assert pedir(cliente, "/regions/xx/activity").status_code == 404


def test_zona_inexistente(cliente):
    assert pedir(cliente, "/regions/uy/activity?zone=nada").status_code == 404


def test_agrupacion_invalida(cliente):
    assert pedir(cliente, "/regions/uy/activity?agg=semana").status_code == 400


def test_fechas_al_reves(cliente):
    assert pedir(cliente, "/regions/uy/activity?from=2024-01-01&to=2023-01-01").status_code == 400


def test_celdas_en_geojson(cliente):
    datos = pedir(cliente, "/regions/uy/cells?date=2023-01-07").json()["data"]
    assert datos["type"] == "FeatureCollection"
    assert len(datos["features"]) == 1
    assert datos["features"][0]["properties"]["satellites"] == ["SNPP"]
    assert pedir(cliente, "/regions/uy/cells?date=2023-01-07&bbox=-58,-35,-57.5,-34").json()["data"]["features"] == []


def test_celdas_rango_maximo(cliente):
    assert pedir(cliente, "/regions/uy/cells?from=2023-01-01&to=2023-03-01").status_code == 400
    assert pedir(cliente, "/regions/uy/cells").status_code == 400


def test_detecciones_incluyen_las_descartadas(cliente):
    datos = pedir(cliente, "/regions/uy/detections?date=2023-01-07").json()["data"]["features"]
    assert sorted(f["properties"]["status"] for f in datos) == ["low_confidence", "ok"]
    solo_viirs = pedir(cliente, "/regions/uy/detections?date=2023-01-07&sensor=VIIRS").json()["data"]["features"]
    assert len(solo_viirs) == 1


def test_climatologia(cliente):
    datos = pedir(cliente, "/regions/uy/climatology").json()["data"]
    assert [f["month"] for f in datos] == list(range(1, 13))


def test_meta_dice_que_tipo_de_dato_es(cliente):
    assert pedir(cliente, "/regions/uy/activity").json()["meta"]["kind"] == "derived"
    assert pedir(cliente, "/regions/uy/cells?date=2023-01-07").json()["meta"]["kind"] == "observed"


def test_etag(cliente):
    primera = pedir(cliente, "/regions/uy/meta")
    segunda = pedir(cliente, "/regions/uy/meta", headers={"If-None-Match": primera.headers["etag"]})
    assert segunda.status_code == 304


def test_toma_la_version_nueva_sin_reiniciar(cliente, tmp_path):
    antes = pedir(cliente, "/regions/uy/activity?agg=year").json()["data"]
    etag_viejo = pedir(cliente, "/regions/uy/meta").headers["etag"]
    publicar_version(tmp_path, "v-prueba-2", celdas_por_dia=2)
    os.utime(tmp_path / "actual.json", (time.time() + 5, time.time() + 5))  # por si el mtime no cambió en el mismo instante
    assert pedir(cliente, "/health").json()["regions"]["uy"]["version"] == "v-prueba-2"
    despues = pedir(cliente, "/regions/uy/activity?agg=year").json()["data"]
    assert despues[0]["index"] == 2 * antes[0]["index"]
    # con la versión nueva, el etag viejo ya no sirve
    assert pedir(cliente, "/regions/uy/meta", headers={"If-None-Match": etag_viejo}).status_code == 200



def test_carpeta_de_datos_en_el_contenedor(monkeypatch):
    # en la imagen el archivo está en /srv/app/store.py (ver src/api/Dockerfile), sin el repo arriba.
    # con DATA_DIR definida no tiene que intentar calcular la ruta del repo (eso rompió el arranque en Cloud Run)
    monkeypatch.setenv("DATA_DIR", "/tmp/data")
    assert str(store._dir_data("/srv/app/store.py")) == "/tmp/data"


def test_resumen_de_zonas_compara_con_lo_normal(cliente):
    datos = pedir(cliente, "/regions/uy/zones/summary?month=2023-01").json()["data"]
    por_zona = {f["zone"]: f for f in datos}
    assert por_zona["UY-AR"]["name"] == "Artigas" and por_zona["UY-AR"]["partial"] is False
    assert por_zona["UY-RO"]["index"] == 0 and por_zona["UY-RO"]["level"] == "normal"  # Rocha nunca tiene fuego
    assert pedir(cliente, "/regions/uy/zones/summary?month=2023-1").status_code == 400
    assert pedir(cliente, "/regions/uy/zones/summary?month=1990-01").status_code == 404


def test_nivel():
    from src.api.app.main import nivel
    assert [nivel(1, 2, 5, 9), nivel(3, 2, 5, 9), nivel(6, 2, 5, 9), nivel(10, 2, 5, 9)] == ["low", "normal", "high", "record"]


def test_climatologia_de_zonas_ordenada_de_menos_a_mas(cliente):
    datos = pedir(cliente, "/regions/uy/zones/climatology?month=1").json()["data"]
    assert [f["zone"] for f in datos] == ["UY-RO", "UY-AR"]
    assert pedir(cliente, "/regions/uy/zones/climatology?month=13").status_code == 400

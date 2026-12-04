"""tests de la descarga desde la API de FIRMS, con respuestas simuladas (no se conecta a internet)"""
from datetime import date

import pandas as pd
import pytest
import shapely

from src.pipeline import config, descarga
from src.pipeline.normalizar import marcar_fuentes_fijas, marcar_fuera_de_pais, marcar_reemplazadas

R = config.REGIONES["uy"]
CABECERA_NRT = "latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,instrument,confidence,version,bright_ti5,frp,daynight"
DISPONIBILIDAD = """data_id,min_date,max_date
MODIS_NRT,2026-08-01,2026-12-03
MODIS_SP,2000-11-01,2026-09-30
VIIRS_SNPP_NRT,2026-08-01,2026-12-03
VIIRS_SNPP_SP,2012-01-20,2026-09-30
VIIRS_NOAA20_NRT,2026-08-01,2026-12-03
VIIRS_NOAA20_SP,2018-04-01,2026-09-30
"""


@pytest.fixture
def raw(tmp_path, monkeypatch):
    """carpeta de datos vacía, con archivos anuales hasta 2025 (vacíos) para cada fuente"""
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    carpeta = tmp_path / "raw" / "uy" / "firms"
    carpeta.mkdir(parents=True)
    for f in R.fuentes:
        (carpeta / f"{f.nombre}_2025.csv").write_text("")
    return tmp_path / "raw" / "uy"


class Respuesta:
    def __init__(self, texto):
        self.texto = texto.encode()

    def read(self):
        return self.texto

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def simular_firms(monkeypatch, clave="CLAVE", pedidos=None):
    def urlopen(req, timeout=None):
        url = req.full_url
        if pedidos is not None:
            pedidos.append(url)
        if f"/{clave}/" not in url:
            return Respuesta("Invalid MAP_KEY.")
        if "data_availability" in url:
            return Respuesta(DISPONIBILIDAD)
        assert "/area/csv/" in url and "/-58.5,-35.25,-53.0,-30.0/" in url  # oeste, sur, este, norte
        return Respuesta(CABECERA_NRT + "\n-33.0,-56.0,320,0.4,0.4,2026-11-30,1700,N,VIIRS,n,2.0NRT,300,1.5,D\n")
    monkeypatch.setattr(descarga.urllib.request, "urlopen", urlopen)
    monkeypatch.setenv("MAP_KEY", clave)


def test_tramos_de_a_cinco_dias():
    t = list(descarga.tramos(date(2026, 1, 1), date(2026, 1, 12)))
    assert t == [(date(2026, 1, 1), date(2026, 1, 5)), (date(2026, 1, 6), date(2026, 1, 10)), (date(2026, 1, 11), date(2026, 1, 12))]


def test_pedidos_empiezan_donde_termina_el_archivo_anual(raw):
    disp = {"VIIRS_SNPP_SP": (date(2012, 1, 20), date(2026, 9, 30)), "VIIRS_SNPP_NRT": (date(2026, 8, 1), date(2026, 12, 3))}
    pedidos = [p for p in descarga.pedidos_api(R, disp, hoy=date(2026, 12, 4)) if p["fuente"] == "viirs-snpp"]
    sp = [p for p in pedidos if p["producto"] == "SP"]
    nrt = [p for p in pedidos if p["producto"] == "NRT"]
    assert sp[0]["desde"] == date(2026, 1, 1) and sp[-1]["hasta"] == date(2026, 9, 30)
    assert nrt[0]["desde"] == date(2026, 10, 1) and nrt[-1]["hasta"] == date(2026, 12, 3)
    # solo se vuelven a bajar los NRT de la última semana
    assert [p["rehacer"] for p in nrt][-2:] == [True, True] and not nrt[0]["rehacer"]
    assert not any(p["rehacer"] for p in sp)


def test_descarga_api_guarda_tramos_y_no_guarda_la_clave(raw, monkeypatch):
    simular_firms(monkeypatch)
    manifiesto = {}
    descarga.descargar_api(R, manifiesto, forzar=False, hoy=date(2026, 12, 4))
    archivos = descarga.archivos_crudos(R)
    api = [a for a in archivos if a["origen"].startswith("api")]
    assert {a["fuente"] for a in api} == {"modis", "viirs-snpp", "viirs-jpss1"}
    assert descarga.cubierto_hasta(R, "viirs-snpp") == date(2026, 12, 3)
    assert descarga.cubierto_hasta(R, "viirs-snpp", origenes=("archivo", "api_sp")) == date(2026, 9, 30)
    assert all("CLAVE" not in m["url"] for m in manifiesto.values())


def test_segunda_corrida_usa_la_cache_y_borra_tramos_viejos(raw, monkeypatch):
    pedidos = []
    simular_firms(monkeypatch, pedidos=pedidos)
    descarga.descargar_api(R, {}, forzar=False, hoy=date(2026, 12, 4))
    viejo = raw / "firms_api" / "viirs-snpp" / "NRT_2026-01-01_2026-01-05.csv"
    viejo.write_text(CABECERA_NRT + "\n")  # un tramo que ya no corresponde (por ejemplo, ahora lo cubre SP)
    pedidos.clear()
    descarga.descargar_api(R, {}, forzar=False, hoy=date(2026, 12, 4))
    tramos = [u for u in pedidos if "/area/" in u]
    assert len(tramos) == 3 * 2  # solo los 2 tramos NRT recientes de cada fuente
    assert not viejo.exists()


def test_las_fallas_muestran_el_motivo_sin_la_clave(raw, monkeypatch):
    simular_firms(monkeypatch)

    def urlopen(req, timeout=None):  # la disponibilidad responde bien, los pedidos de datos no
        if "data_availability" in req.full_url:
            return Respuesta(DISPONIBILIDAD)
        return Respuesta("Invalid API call.")
    monkeypatch.setattr(descarga.urllib.request, "urlopen", urlopen)
    resumen = descarga.descargar_api(R, {}, forzar=False, hoy=date(2026, 12, 4))
    motivos = [v for v in resumen.values() if v.startswith("FALLÓ")]
    assert motivos and all("Invalid API call" in m and "CLAVE" not in m for m in motivos)


def test_clave_invalida_falla(raw, monkeypatch):
    simular_firms(monkeypatch)
    monkeypatch.setenv("MAP_KEY", "OTRA")
    with pytest.raises(RuntimeError):
        descarga.descargar_api(R, {}, forzar=False, hoy=date(2026, 12, 4))


def test_sin_clave_no_se_usa_la_api(raw, monkeypatch):
    monkeypatch.delenv("MAP_KEY", raising=False)
    assert "sin MAP_KEY" in descarga.descargar_api(R, {}, forzar=False)["api"]


def test_vale_el_mejor_origen_para_cada_dia():
    det = pd.DataFrame({"fuente": ["viirs-snpp"] * 3, "fecha": [date(2026, 1, 2)] * 3, "origen": ["archivo", "api_sp", "api_nrt"],
                        "estado": ["ok"] * 3})
    cobertura = pd.DataFrame([("viirs-snpp", "archivo", date(2026, 1, 1), date(2026, 12, 31)),
                              ("viirs-snpp", "api_sp", date(2026, 1, 1), date(2026, 1, 5)),
                              ("viirs-snpp", "api_nrt", date(2026, 1, 1), date(2026, 1, 5))],
                             columns=["fuente", "origen", "desde", "hasta"])
    assert marcar_reemplazadas(det, cobertura)["estado"].tolist() == ["ok", "reemplazada", "reemplazada"]
    # si el archivo anual no cubre ese día, gana SP
    assert marcar_reemplazadas(det.iloc[1:], cobertura.iloc[1:])["estado"].tolist() == ["ok", "reemplazada"]


def test_nrt_en_celda_de_fuente_fija():
    det = pd.DataFrame({"lat": [-33.001, -33.004, -33.5], "lon": [-56.001, -56.004, -56.5],
                        "tipo": pd.array([2, pd.NA, pd.NA], dtype="Int8"), "estado": ["no_vegetacion", "ok", "ok"]})
    assert marcar_fuentes_fijas(det)["estado"].tolist() == ["no_vegetacion", "fuente_fija", "ok"]


def test_lo_de_la_api_fuera_del_pais_se_descarta():
    pais = shapely.box(-58, -35, -53, -30)
    det = pd.DataFrame({"lat": [-33.0, -33.0, -33.0, -33.0], "lon": [-56.0, -58.5, -58.003, -58.5],
                        "origen": ["api_nrt", "api_nrt", "api_nrt", "archivo"], "estado": ["ok"] * 4})
    # adentro / afuera / a 300 m del borde (entra por el margen) / afuera pero del archivo anual (FIRMS ya lo asignó)
    assert marcar_fuera_de_pais(det, pais)["estado"].tolist() == ["ok", "fuera_de_pais", "ok", "ok"]

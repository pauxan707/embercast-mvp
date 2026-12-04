"""tests del pipeline con datos chicos armados a mano (no hace falta descargar nada)"""
from pathlib import Path

import pandas as pd
import pytest
import shapely

from src.pipeline.calibrar import VERSIONES, calibrar, conteo_diario, factores
from src.pipeline.grilla import asignar_zonas, celdas_activas
from src.pipeline.normalizar import normalizar

CABECERA_MODIS = "latitude,longitude,brightness,scan,track,acq_date,acq_time,satellite,instrument,confidence,version,bright_t31,frp,daynight,type"
CABECERA_VIIRS = "latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,instrument,confidence,version,bright_ti5,frp,daynight,type"


def csv(cabecera, filas):
    from io import StringIO
    return pd.read_csv(StringIO(cabecera + "\n" + "\n".join(filas)), dtype=str)


def test_confianza_modis_en_tres_niveles():
    crudo = csv(CABECERA_MODIS, [
        "-33.0,-56.0,320,1,1,2020-01-01,1300,Terra,MODIS,29,6.1,300,5,D,0",
        "-33.0,-56.0,320,1,1,2020-01-01,1300,Terra,MODIS,30,6.1,300,5,D,0",
        "-33.0,-56.0,320,1,1,2020-01-01,1300,Aqua,MODIS,79,6.1,300,5,D,0",
        "-33.0,-56.0,320,1,1,2020-01-01,1300,Aqua,MODIS,80,6.1,300,5,D,0",
    ])
    d = normalizar(crudo)
    assert list(d["confianza"]) == ["baja", "nominal", "nominal", "alta"]
    assert list(d["satelite"]) == ["Terra", "Terra", "Aqua", "Aqua"]


def test_no_vegetacion_se_marca_antes_que_baja_confianza():
    crudo = csv(CABECERA_VIIRS, [
        "-33.0,-56.0,320,0.4,0.4,2020-01-01,1700,N,VIIRS,l,2,300,1,D,2",  # fuente fija y además baja confianza
        "-33.0,-56.0,320,0.4,0.4,2020-01-01,1700,N,VIIRS,l,2,300,1,D,0",
        "-33.0,-56.0,320,0.4,0.4,2020-01-01,1700,N,VIIRS,n,2,300,1,D,0",
    ])
    assert list(normalizar(crudo)["estado"]) == ["no_vegetacion", "baja_confianza", "ok"]


def test_nrt_sin_columna_tipo():
    # los datos NRT no traen la columna type, entonces no se puede saber si es vegetación y no se descarta
    crudo = csv(CABECERA_VIIRS.replace(",type", ""), ["-33.0,-56.0,320,0.4,0.4,2026-01-01,1700,N,VIIRS,n,2.0NRT,300,1,D"])
    d = normalizar(crudo)
    assert d["tipo"].isna().all()
    assert list(d["producto"]) == ["NRT"]
    assert list(d["estado"]) == ["ok"]


def test_varias_detecciones_en_la_misma_celda_cuentan_una_vez():
    crudo = csv(CABECERA_VIIRS, [
        "-33.001,-56.001,320,0.4,0.4,2020-01-01,1700,N,VIIRS,n,2,300,1,D,0",
        "-33.004,-56.006,320,0.4,0.4,2020-01-01,1700,N,VIIRS,n,2,300,3,D,0",   # misma celda de 1 km
        "-33.020,-56.001,320,0.4,0.4,2020-01-01,1700,N,VIIRS,n,2,300,1,D,0",   # otra celda
        "-33.001,-56.001,320,0.4,0.4,2020-01-02,1700,N,VIIRS,n,2,300,1,D,0",   # misma celda, otro día
        "-33.001,-56.001,320,0.4,0.4,2020-01-02,1700,N,VIIRS,l,2,300,1,D,0",   # baja confianza, no cuenta
    ])
    ca = celdas_activas(normalizar(crudo))
    assert len(ca) == 3
    primera = ca[(ca["fecha"].astype(str) == "2020-01-01") & (ca["celda_i"] == -3301)].iloc[0]
    assert primera["n_detecciones"] == 2 and primera["frp_max"] == 3 and primera["frp_suma"] == 4


def test_zona_por_centro_y_tolerancia():
    zonas = pd.DataFrame({"zona_id": ["A"], "geom": [shapely.box(-57, -34, -56, -33)]})
    celdas = pd.DataFrame({
        "celda_i": [-3350, -3299, -3290],   # adentro / a ~0.005° del borde / a ~0.095° del borde
        "celda_j": [-5650, -5650, -5650],
    })
    assert list(asignar_zonas(celdas, zonas, tolerancia=0.03).fillna("-")) == ["A", "A", "-"]


# calibración
def test_shrinkage_tira_las_zonas_chicas_hacia_el_nacional():
    d = pd.DataFrame({"zona_id": ["grande", "chica"], "modis": [1000.0, 2.0], "viirs": [2000.0, 20.0]})
    k_nac, k_zona = factores(d, "modis", shrinkage=200)
    assert k_nac == pytest.approx(2020 / 1002)
    assert k_zona["grande"] == pytest.approx((2000 + k_nac * 200) / 1200)
    # la zona chica da 10 si se divide directo, pero con 2 celdas no es confiable y queda cerca del nacional
    assert abs(k_zona["chica"] - k_nac) < 0.2


def test_terra_y_aqua_en_la_misma_celda_cuentan_una_vez():
    ca = pd.DataFrame({"zona_id": ["A", "A", "A"], "fecha": ["2020-01-01"] * 3, "satelite": ["Terra", "Aqua", "Aqua"],
                       "celda_i": [1, 1, 2], "celda_j": [1, 1, 1]})
    assert conteo_diario(ca, ["Terra", "Aqua"])["celdas"].tolist() == [2]


CELDAS = Path(__file__).resolve().parents[1] / "data" / "work" / "uy" / "celdas_activas.parquet"


@pytest.mark.skipif(not CELDAS.exists(), reason="requiere correr el pipeline (descargar, normalizar, grilla)")
def test_v1_reproduce_el_hackaton():
    # números que dio el pipeline del hackatón (están en data/uy/harmonized.json)
    cal = calibrar(pd.read_parquet(CELDAS), VERSIONES["v1"])
    assert cal["factor_nacional"]["modis"] == pytest.approx(2.398, abs=0.001)
    assert cal["factor_nacional"]["terra"] == pytest.approx(7.731, abs=0.001)
    assert cal["dispersion"]["sd_log_anio"] == pytest.approx(0.139, abs=0.001)
    adelante = cal["validaciones"]["hacia_adelante"]
    assert adelante["factor_ajustado"] == pytest.approx(2.206, abs=0.001)
    # estos dan parecido pero no igual: ahora cada celda va a la zona por su centro exacto, y el hackatón
    # usaba una grilla de 0.05° y descartaba las celdas de la costa
    assert adelante["error_anual_pct"] == pytest.approx(14.2, abs=1)
    assert adelante["sesgo_total_pct"] == pytest.approx(-13.3, abs=1)


def test_celda_con_alguna_deteccion_nrt_queda_nrt():
    det = pd.DataFrame({"fecha": ["2026-01-01"] * 2, "sensor": ["VIIRS"] * 2, "satelite": ["SNPP"] * 2,
                        "lat": [-33.001, -33.002], "lon": [-56.001, -56.002], "frp": [1.0, 1.0],
                        "producto": ["SP", "NRT"], "estado": ["ok", "ok"]})
    assert celdas_activas(det)["producto"].tolist() == ["NRT"]

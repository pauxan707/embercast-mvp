"""tests del pipeline con datos chicos armados a mano (no hace falta descargar nada)"""
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import shapely

from src.pipeline.armonizar import TOTAL, armonizar_diario, climatologia, mensual
from src.pipeline.calibrar import VERSIONES, calibrar, conteo_diario, factores
from src.pipeline.grilla import asignar_zonas, celdas_activas
from src.pipeline.normalizar import normalizar
from src.pipeline.publicar import control_contra_anterior, control_fechas_completas, control_valores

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


# armonización y publicación
CAL = {"version": "prueba", "dispersion": {"sd_log_anio": 0.1},
       "parametros": {"modis": ["Terra", "Aqua"], "referencia": ["SNPP"], "inicio_viirs": "2012-01-20", "inicio_aqua": "2002-07-04"},
       "zonas": [{"zona_id": "A", "k": 2.0, "kT": 8.0}, {"zona_id": "B", "k": 3.0, "kT": 9.0}]}


def celdas(filas):
    return pd.DataFrame(filas, columns=["zona_id", "fecha", "satelite", "celda_i", "celda_j"])


def test_indice_usa_la_fuente_que_corresponde_a_cada_epoca():
    ca = celdas([
        ("A", "2001-01-01", "Terra", 1, 1),   # antes de Aqua: Terra * kT
        ("A", "2005-01-01", "Terra", 1, 1),   # Terra + Aqua (misma celda, cuenta 1) * k
        ("A", "2005-01-01", "Aqua", 1, 1),
        ("A", "2005-01-01", "Aqua", 1, 2),
        ("A", "2015-01-01", "Aqua", 1, 1),    # con VIIRS se ignora MODIS
        ("A", "2015-01-01", "SNPP", 1, 1),
    ])
    d = armonizar_diario(ca, CAL, ["A", "B"], date(2001, 1, 1), date(2015, 1, 1)).set_index(["zona_id", "fecha"])
    assert d.loc[("A", pd.Timestamp("2001-01-01")), "indice"] == 8.0
    assert d.loc[("A", pd.Timestamp("2005-01-01")), "indice"] == 4.0
    assert d.loc[("A", pd.Timestamp("2015-01-01")), "indice"] == 1.0
    assert d.loc[("A", pd.Timestamp("2015-01-01")), "indice_alto"] == 1.0  # con VIIRS no hay banda
    # la tabla es densa: también están los días sin fuego y la zona B
    assert len(d) == 2 * len(pd.date_range("2001-01-01", "2015-01-01"))
    assert d.loc[("B", pd.Timestamp("2001-01-01")), "indice"] == 0


def test_mensual_y_climatologia():
    ca = celdas([("A", f"{anio}-01-10", "SNPP", 1, j) for anio in (2013, 2014, 2015) for j in range(anio - 2012)])
    diario = armonizar_diario(ca, CAL, ["A"], date(2013, 1, 1), date(2015, 12, 31))
    m = mensual(diario)
    ene = m[(m["zona_id"] == "A") & (m["mes_del_anio"] == 1)]
    assert ene["indice"].tolist() == [1, 2, 3]
    assert m.loc[m["zona_id"] == TOTAL, "indice"].sum() == 6
    c = climatologia(m).set_index(["zona_id", "mes_del_anio"])
    assert c.loc[("A", 1), "mediana"] == 2 and c.loc[("A", 1), "anios"] == 3


def test_controles_detectan_problemas():
    ca = celdas([("A", "2015-01-01", "SNPP", 1, 1)])
    diario = armonizar_diario(ca, CAL, ["A"], date(2015, 1, 1), date(2015, 1, 10))
    assert control_fechas_completas(diario) == [] and control_valores(diario) == []
    assert control_fechas_completas(diario.drop(index=3))       # falta un día
    roto = diario.copy()
    roto.loc[0, "indice"] = -1
    assert control_valores(roto)
    # la nueva versión llega hasta antes que la anterior
    assert control_contra_anterior(diario[diario["fecha"] < "2015-01-05"], diario)
    # el histórico cambió mucho
    duplicado = diario.assign(indice=diario["indice"] * 2)
    assert control_contra_anterior(duplicado, diario)


# calibración v2: NOAA-20 de respaldo
CAL_V2 = {**CAL, "version": "v2",
          "parametros": {**CAL["parametros"], "respaldo": {"satelites": ["NOAA20"]}},
          "respaldo": {"dispersion": {"sd_log_anio": 0.05}},
          "zonas": [{"zona_id": "A", "k": 2.0, "kT": 8.0, "kN": 0.9}, {"zona_id": "B", "k": 3.0, "kT": 9.0, "kN": 1.1}]}


def test_sin_snpp_se_usa_noaa20_calibrado():
    ca = celdas([
        ("A", "2026-11-01", "SNPP", 1, 1),
        ("A", "2026-11-01", "NOAA20", 1, 1), ("A", "2026-11-01", "NOAA20", 1, 2),  # con S-NPP, NOAA-20 se ignora
        ("A", "2026-11-05", "NOAA20", 1, 1), ("A", "2026-11-05", "NOAA20", 1, 2),
        ("A", "2026-11-05", "Aqua", 1, 1),
    ])
    dias = pd.date_range("2026-11-01", "2026-11-06")
    cubiertos = {"referencia": set(dias[:2]), "respaldo": set(dias[:5])}  # S-NPP hasta el 2, NOAA-20 hasta el 5
    d = armonizar_diario(ca, CAL_V2, ["A"], date(2026, 11, 1), date(2026, 11, 6), cubiertos).set_index("fecha")
    assert d.loc["2026-11-01", "fuente"] == "viirs" and d.loc["2026-11-01", "indice"] == 1
    assert d.loc["2026-11-05", "fuente"] == "noaa20_calibrado"
    assert d.loc["2026-11-05", "indice"] == pytest.approx(0.9 * 2)
    assert d.loc["2026-11-05", "indice_alto"] == pytest.approx(0.9 * 2 * np.exp(0.05))
    # si no hay ni S-NPP ni NOAA-20, queda MODIS calibrado
    assert d.loc["2026-11-06", "fuente"] == "modis_calibrado"


def test_v1_sin_respaldo_no_usa_noaa20():
    ca = celdas([("A", "2026-11-05", "NOAA20", 1, 1)])
    cubiertos = {"referencia": set(), "respaldo": set(pd.date_range("2026-11-05", "2026-11-05"))}
    d = armonizar_diario(ca, CAL, ["A"], date(2026, 11, 5), date(2026, 11, 5), cubiertos)
    assert d["fuente"].tolist() == ["modis_calibrado"]


@pytest.mark.skipif(not CELDAS.exists(), reason="requiere correr el pipeline (descargar, normalizar, grilla)")
def test_v2_mantiene_modis_y_calibra_noaa20():
    ca = pd.read_parquet(CELDAS)
    v1, v2 = calibrar(ca, VERSIONES["v1"]), calibrar(ca, VERSIONES["v2"])
    assert v2["factor_nacional"] == v1["factor_nacional"]  # la parte de MODIS no cambia
    assert 0.8 < v2["respaldo"]["factor_nacional"] < 1.2   # NOAA-20 y S-NPP ven casi lo mismo
    assert v2["respaldo"]["validacion"]["error_anual_pct"] < 10

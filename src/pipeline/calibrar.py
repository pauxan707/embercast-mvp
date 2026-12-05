"""paso 3: calibración entre sensores. se corre a mano cuando decidimos recalibrar, no todos los días
lee celdas_activas.parquet y escribe data/calibracion/<region>/<version>.json

el factor es cuántas celdas activas ve VIIRS S-NPP por cada celda que ve MODIS, medido en los años en que
están los dos (desde 2012). con ese factor pasamos los años de antes a "celdas equivalentes a VIIRS"

factor de cada zona:
    k_zona = (celdas_viirs + k_nacional * S) / (celdas_modis + S)
S es el shrinkage: es como sumarle a la zona S celdas con el factor nacional. si la zona tiene muchos datos
casi no cambia nada, si tiene pocos el factor queda cerca del nacional (así no se dispara por ruido)

hay dos factores por zona: k (Terra + Aqua, desde julio 2002) y kT (solo Terra, para antes de Aqua)

las versiones están en VERSIONES. para probar otra cosa se agrega una versión nueva, no se edita una que
ya existe, así siempre sabemos con qué parámetros salió cada resultado"""
import hashlib
import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from .config import Region, dir_calibracion, dir_raw, dir_work

VERSIONES = {
    # v1: igual que en el hackatón. sirve para comprobar que el código nuevo da lo mismo
    "v1": {
        "descripcion": "Método del hackatón: toda la superposición 2012-2025, MODIS = Terra + Aqua",
        "referencia": ["SNPP"],
        "modis": ["Terra", "Aqua"],
        "inicio_viirs": "2012-01-20",
        "inicio_aqua": "2002-07-04",
        "ajuste": ["2012-01-20", "2025-12-31"],
        "shrinkage": 200.0,
        "validaciones": {
            # la del hackatón: se ajusta con los primeros años y se prueba con los últimos
            "hacia_adelante": {"ajuste": ["2012-01-20", "2018-12-31"], "prueba": ["2019-01-01", "2025-12-31"]},
            # al revés, que es como usamos el factor en realidad (para llevar el pasado a unidades VIIRS)
            "hacia_atras": {"ajuste": ["2015-01-01", "2025-12-31"], "prueba": ["2012-01-20", "2014-12-31"]},
        },
    },
    # v2: lo mismo que v1 para MODIS, más NOAA-20 de respaldo para los días que S-NPP no cubre
    # (S-NPP dejó de tener datos en FIRMS el 02/11/2026)
    "v2": {
        "descripcion": "v1 + NOAA-20 de respaldo para los días sin S-NPP",
        "referencia": ["SNPP"],
        "modis": ["Terra", "Aqua"],
        "inicio_viirs": "2012-01-20",
        "inicio_aqua": "2002-07-04",
        "ajuste": ["2012-01-20", "2025-12-31"],
        "shrinkage": 200.0,
        "validaciones": {
            "hacia_adelante": {"ajuste": ["2012-01-20", "2018-12-31"], "prueba": ["2019-01-01", "2025-12-31"]},
            "hacia_atras": {"ajuste": ["2015-01-01", "2025-12-31"], "prueba": ["2012-01-20", "2014-12-31"]},
        },
        "respaldo": {
            "satelites": ["NOAA20"],
            "ajuste": ["2019-01-01", "2025-12-31"],  # los años completos en que funcionaron los dos
            "validacion": {"ajuste": ["2019-01-01", "2022-12-31"], "prueba": ["2023-01-01", "2025-12-31"]},
        },
    },
}


def conteo_diario(ca: pd.DataFrame, satelites: list) -> pd.DataFrame:
    """cantidad de celdas activas por zona y día, juntando los satélites pedidos.
    si Terra y Aqua ven la misma celda el mismo día cuenta una sola vez"""
    d = ca[ca["satelite"].isin(satelites)].drop_duplicates(["fecha", "celda_i", "celda_j"])
    return d.groupby(["zona_id", "fecha"]).size().rename("celdas").reset_index()


def tabla_superposicion(ca: pd.DataFrame, p: dict) -> pd.DataFrame:
    """celdas de MODIS, Terra y VIIRS por zona y día, solo desde que existe VIIRS"""
    m = conteo_diario(ca, p["modis"]).rename(columns={"celdas": "modis"})
    t = conteo_diario(ca, ["Terra"]).rename(columns={"celdas": "terra"})
    v = conteo_diario(ca, p["referencia"]).rename(columns={"celdas": "viirs"})
    d = m.merge(t, how="outer").merge(v, how="outer").fillna(0)
    d["fecha"] = pd.to_datetime(d["fecha"])
    return d[d["fecha"] >= p["inicio_viirs"]]


def ventana(d: pd.DataFrame, rango) -> pd.DataFrame:
    return d[(d["fecha"] >= rango[0]) & (d["fecha"] <= rango[1])]


def factores(d: pd.DataFrame, col_modis: str, shrinkage: float):
    """devuelve el factor nacional y una Series con el factor de cada zona.
    col_modis es la columna del sensor que se lleva a unidades de VIIRS S-NPP (modis, terra o noaa20)"""
    por_zona = d.groupby("zona_id")[[col_modis, "viirs"]].sum()
    k_nac = por_zona["viirs"].sum() / por_zona[col_modis].sum()
    k_zona = (por_zona["viirs"] + k_nac * shrinkage) / (por_zona[col_modis] + shrinkage)
    return float(k_nac), k_zona


def validar(d: pd.DataFrame, ajuste, prueba, shrinkage: float, col="modis") -> dict:
    """calcula los factores con unos años y mira qué tan bien predicen VIIRS S-NPP a partir de otro sensor
    (MODIS, o NOAA-20 para el respaldo) en otros años"""
    k_nac, k_zona = factores(ventana(d, ajuste), col, shrinkage)
    p = ventana(d, prueba).copy()
    p["modis"] = p[col]  # el resto de la función usa "modis" como nombre del sensor que se calibra
    p["pred"] = p["modis"] * p["zona_id"].map(k_zona).fillna(k_nac)
    p["mes"] = p["fecha"].dt.to_period("M")
    p["anio"] = p["fecha"].dt.year
    mensual = p.groupby("mes")[["pred", "viirs"]].sum()
    anual = p.groupby("anio")[["pred", "viirs", "modis"]].sum()

    def mape(a, b):
        return float(np.mean(np.abs(a - b) / b) * 100)

    return {
        "ajuste": ajuste, "prueba": prueba,
        "factor_ajustado": round(k_nac, 3),
        "r_mensual": round(float(np.corrcoef(mensual["pred"], mensual["viirs"])[0, 1]), 3),
        "error_anual_pct": round(mape(anual["pred"], anual["viirs"]), 1),
        "error_anual_sin_armonizar_pct": round(mape(anual["modis"], anual["viirs"]), 1),
        "sesgo_total_pct": round(float((anual["pred"].sum() - anual["viirs"].sum()) / anual["viirs"].sum() * 100), 1),
        "por_anio": [{"anio": int(a), "predicho": round(float(f.pred)), "observado": int(f.viirs), col: int(f.modis)}
                     for a, f in anual.iterrows()],
    }


def dispersion(d: pd.DataFrame, k_zona: pd.Series, col="modis") -> dict:
    """cuánto se mueve el cociente VIIRS/MODIS (o VIIRS/NOAA-20): año a año (nacional) y mes a mes en cada zona"""
    d = d.assign(modis=d[col])
    anual = d.assign(anio=d["fecha"].dt.year).groupby("anio")[["viirs", "modis"]].sum()
    cocientes = anual["viirs"] / anual["modis"].clip(lower=1)
    zm = d.assign(mes=d["fecha"].dt.to_period("M")).groupby(["zona_id", "mes"])[["viirs", "modis"]].sum().reset_index()
    zm = zm[(zm["modis"] >= 5) & (zm["viirs"] > 0)]  # meses con pocos datos se ignoran
    log_res = np.log(zm["viirs"] / (zm["zona_id"].map(k_zona) * zm["modis"]))
    return {
        "sd_log_anio": round(float(np.std(np.log(cocientes), ddof=1)), 3),
        "sd_log_mes": round(float(np.std(log_res)), 3),
        "cociente_por_anio": {int(a): round(float(c), 3) for a, c in cocientes.items()},
    }


def respaldo(ca: pd.DataFrame, p: dict, zonas: list) -> dict:
    """factor del satélite de respaldo (NOAA-20) a unidades de S-NPP, con su dispersión y su validación.
    solo usa los días en que los dos observaron (que alguno haya visto fuego ese día en la región)"""
    r = p["respaldo"]
    n = conteo_diario(ca, r["satelites"]).rename(columns={"celdas": "noaa20"})
    v = conteo_diario(ca, p["referencia"]).rename(columns={"celdas": "viirs"})
    d = n.merge(v, how="outer").fillna(0)
    d["fecha"] = pd.to_datetime(d["fecha"])
    ajuste = ventana(d, r["ajuste"])
    k_nac, k_zona = factores(ajuste, "noaa20", p["shrinkage"])
    val = r["validacion"]
    return {
        "factor_nacional": round(k_nac, 4),
        "zonas": {z: round(float(k_zona.get(z, k_nac)), 4) for z in zonas},
        "dispersion": dispersion(ajuste, k_zona, col="noaa20"),
        "validacion": validar(d, val["ajuste"], val["prueba"], p["shrinkage"], col="noaa20"),
    }


def calibrar(ca: pd.DataFrame, p: dict) -> dict:
    """calcula una versión de la calibración y la devuelve como diccionario"""
    d = tabla_superposicion(ca, p)
    zonas = sorted(ca["zona_id"].unique())
    ajuste = ventana(d, p["ajuste"])
    k_nac, k_zona = factores(ajuste, "modis", p["shrinkage"])
    kt_nac, kt_zona = factores(ajuste, "terra", p["shrinkage"])
    extra = {}
    if "respaldo" in p:
        res = respaldo(ca, p, zonas)
        extra["respaldo"] = {k: v for k, v in res.items() if k != "zonas"}
    return {
        "parametros": p,
        "factor_nacional": {"modis": round(k_nac, 4), "terra": round(kt_nac, 4)},
        "zonas": [{"zona_id": z, "k": round(float(k_zona.get(z, k_nac)), 4), "kT": round(float(kt_zona.get(z, kt_nac)), 4),
                   **({"kN": res["zonas"][z]} if extra else {}),  # factor NOAA-20 -> S-NPP
                   "celdas_modis_ajuste": int(ajuste.loc[ajuste.zona_id == z, "modis"].sum()),
                   "celdas_viirs_ajuste": int(ajuste.loc[ajuste.zona_id == z, "viirs"].sum())} for z in zonas],
        **extra,
        "dispersion": dispersion(ajuste, k_zona),
        "validaciones": {nombre: validar(d, v["ajuste"], v["prueba"], p["shrinkage"])
                         for nombre, v in p["validaciones"].items()},
    }


def correr(r: Region, version: str, forzar: bool = False) -> dict:
    if version not in VERSIONES:
        raise SystemExit(f"Versión desconocida: {version!r}. Definidas: {sorted(VERSIONES)}")
    salida = dir_calibracion(r) / f"{version}.json"
    if salida.exists() and not forzar:
        raise SystemExit(f"{salida} ya existe. Una calibración publicada no se cambia: definir una versión nueva.")

    ca = pd.read_parquet(dir_work(r) / "celdas_activas.parquet")
    resultado = {"version": version, "region": r.clave,
                 "creada": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 # hash del manifiesto, para saber con qué datos crudos se calibró
                 "huella_datos": hashlib.sha256((dir_raw(r) / "manifiesto.json").read_bytes()).hexdigest()[:16],
                 **calibrar(ca, VERSIONES[version])}
    salida.parent.mkdir(parents=True, exist_ok=True)
    salida.write_text(json.dumps(resultado, indent=1, ensure_ascii=False, default=str), encoding="utf-8")

    return {"archivo": str(salida), "factor_nacional": resultado["factor_nacional"],
            "respaldo": {k: v for k, v in resultado.get("respaldo", {}).items() if k != "dispersion"} or None,
            "dispersion": {k: v for k, v in resultado["dispersion"].items() if k != "cociente_por_anio"},
            "validaciones": {n: {k: v for k, v in val.items() if k != "por_anio"} for n, val in resultado["validaciones"].items()}}


def vigente(r: Region) -> dict:
    """devuelve la calibración que se usa en la corrida diaria"""
    ruta = dir_calibracion(r) / f"{r.calibracion_vigente}.json"
    if not ruta.exists():
        raise SystemExit(f"No existe {ruta}: correr `python -m src.pipeline calibrar {r.clave} {r.calibracion_vigente}`")
    return json.loads(ruta.read_text(encoding="utf-8"))


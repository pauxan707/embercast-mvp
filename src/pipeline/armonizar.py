"""paso 4: calcula el índice armonizado aplicando la calibración vigente
lee celdas_activas.parquet y la calibración, escribe en data/work/<region>/:

- armonizado_diario.parquet: una fila por zona y día, también los días sin fuego (para el modelo un 0 es un dato)
- armonizado_mensual.parquet: lo mismo sumado por mes, con una fila extra por mes para el total de la región
- climatologia_mensual.parquet: para cada zona y mes del año, la mediana y los percentiles de los años completos.
  sirve para comparar un mes con lo normal (lo pide la consigna)

el índice está en "celdas activas equivalentes a VIIRS S-NPP":
- desde que hay VIIRS (20/01/2012): las celdas de VIIRS, tal cual
- desde que hay Aqua (04/07/2002): celdas de MODIS (Terra + Aqua) * k de la zona
- antes: celdas de Terra * kT de la zona

la banda (indice_bajo, indice_alto) es el índice * exp(-+ sd_log_anio), o sea cuánto varió el factor de un año
a otro. solo aplica a los días calibrados, en los días con VIIRS la banda es el mismo valor"""
import json
from datetime import date

import numpy as np
import pandas as pd

from .calibrar import conteo_diario, vigente
from .config import Region, dir_work
from .descarga import cubierto_hasta

TOTAL = "total"  # zona_id de las filas con el total de la región
FUENTE_DE_SATELITE = {"Terra": "modis", "Aqua": "modis", "SNPP": "viirs-snpp", "NOAA20": "viirs-jpss1"}


def ultimo_dia(r: Region, cal: dict) -> date:
    """último día que cubren los datos del sensor de referencia (archivo anual o API).
    los días sin fuego también cuentan: si el archivo cubre el día y no hay detecciones, es un 0 real"""
    fuentes = {FUENTE_DE_SATELITE[s] for s in cal["parametros"]["referencia"]}
    return min(cubierto_hasta(r, f) for f in fuentes)


def armonizar_diario(ca: pd.DataFrame, cal: dict, zonas: list, inicio: date, fin: date) -> pd.DataFrame:
    """tabla densa zona x día con los conteos de cada sensor y el índice"""
    p = cal["parametros"]
    conteos = {
        "celdas_modis": conteo_diario(ca, p["modis"]),
        "celdas_terra": conteo_diario(ca, ["Terra"]),
        "celdas_viirs": conteo_diario(ca, p["referencia"]),
    }
    # todas las combinaciones zona x día, después se pegan los conteos y lo que falta es 0
    dias = pd.date_range(inicio, fin, freq="D")
    d = pd.MultiIndex.from_product([zonas, dias], names=["zona_id", "fecha"]).to_frame(index=False)
    for col, c in conteos.items():
        c = c.assign(fecha=pd.to_datetime(c["fecha"])).rename(columns={"celdas": col})
        d = d.merge(c, on=["zona_id", "fecha"], how="left")
        d[col] = d[col].fillna(0).astype("int32")

    factores = pd.DataFrame(cal["zonas"]).set_index("zona_id")
    k = d["zona_id"].map(factores["k"])
    kt = d["zona_id"].map(factores["kT"])
    con_viirs = d["fecha"] >= p["inicio_viirs"]
    con_aqua = d["fecha"] >= p["inicio_aqua"]

    d["indice"] = np.where(con_viirs, d["celdas_viirs"], np.where(con_aqua, k * d["celdas_modis"], kt * d["celdas_terra"]))
    d["fuente"] = np.where(con_viirs, "viirs", np.where(con_aqua, "modis_calibrado", "terra_calibrado"))
    sd = cal["dispersion"]["sd_log_anio"]
    d["indice_bajo"] = np.where(con_viirs, d["indice"], d["indice"] * np.exp(-sd))
    d["indice_alto"] = np.where(con_viirs, d["indice"], d["indice"] * np.exp(sd))
    d["version_calibracion"] = cal["version"]
    return d


def mensual(diario: pd.DataFrame) -> pd.DataFrame:
    """suma por zona y mes, más el total de la región"""
    cols = ["celdas_modis", "celdas_terra", "celdas_viirs", "indice", "indice_bajo", "indice_alto"]
    d = diario.assign(mes=diario["fecha"].dt.to_period("M"))
    por_zona = d.groupby(["zona_id", "mes"]).agg(**{c: (c, "sum") for c in cols}, dias=("fecha", "size"),
                                                fuente=("fuente", lambda s: s.iloc[0] if s.nunique() == 1 else "mixto"))
    por_zona = por_zona.reset_index()
    # el total se suma de las zonas ya agregadas por mes (dias y fuente salen de cualquier zona, son iguales)
    total = por_zona.groupby("mes").agg(**{c: (c, "sum") for c in cols}, dias=("dias", "first"), fuente=("fuente", "first")).reset_index()
    total["zona_id"] = TOTAL
    m = pd.concat([por_zona, total], ignore_index=True)
    m["anio"] = m["mes"].dt.year
    m["mes_del_anio"] = m["mes"].dt.month
    m["mes"] = m["mes"].astype(str)  # "2023-01", más simple para guardar y para la API
    return m


def climatologia(m: pd.DataFrame) -> pd.DataFrame:
    """para cada zona y mes del año: mediana, percentiles 25 y 75, media, mínimo y máximo del índice.
    se usan solo meses completos de años completos"""
    dias_mes = pd.PeriodIndex(m["mes"], freq="M").days_in_month
    completos = m[m["dias"] == dias_mes]
    anios_completos = completos.groupby("anio")["mes_del_anio"].nunique()
    anios_completos = anios_completos[anios_completos == 12].index
    base = completos[completos["anio"].isin(anios_completos)]
    c = base.groupby(["zona_id", "mes_del_anio"])["indice"].agg(
        mediana="median", p25=lambda s: s.quantile(0.25), p75=lambda s: s.quantile(0.75),
        media="mean", minimo="min", maximo="max", anios="count").reset_index()
    c["desde"] = int(anios_completos.min())
    c["hasta"] = int(anios_completos.max())
    return c


def correr(r: Region) -> dict:
    ca = pd.read_parquet(dir_work(r) / "celdas_activas.parquet")
    cal = vigente(r)
    zonas = sorted(z["properties"]["id"] for z in json.loads((dir_work(r) / "zonas.geojson").read_text(encoding="utf-8"))["features"])

    inicio = pd.to_datetime(ca["fecha"]).min().replace(day=1).date()  # desde el primer mes con datos
    fin = ultimo_dia(r, cal)

    diario = armonizar_diario(ca, cal, zonas, inicio, fin)
    m = mensual(diario)
    clima = climatologia(m)

    # al mensual le agregamos la mediana histórica de ese mes, así comparar con lo normal es directo
    m = m.merge(clima[["zona_id", "mes_del_anio", "mediana"]].rename(columns={"mediana": "mediana_historica"}),
                on=["zona_id", "mes_del_anio"], how="left")

    diario.to_parquet(dir_work(r) / "armonizado_diario.parquet", index=False)
    m.to_parquet(dir_work(r) / "armonizado_mensual.parquet", index=False)
    clima.to_parquet(dir_work(r) / "climatologia_mensual.parquet", index=False)

    anual = diario.groupby(diario["fecha"].dt.year)["indice"].sum().round()
    return {"desde": inicio, "hasta": fin, "calibracion": cal["version"], "filas_diario": len(diario),
            "filas_mensual": len(m), "indice_por_anio": anual.astype(int).to_dict()}

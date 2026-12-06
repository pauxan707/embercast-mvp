"""paso 4: calcula el índice armonizado aplicando la calibración vigente
lee celdas_activas.parquet y la calibración, escribe en data/work/<region>/:

- armonizado_diario.parquet: una fila por zona y día, también los días sin fuego (para el modelo un 0 es un dato)
- armonizado_mensual.parquet: lo mismo sumado por mes, con una fila extra por mes para el total de la región
- climatologia_mensual.parquet: para cada zona y mes del año, la mediana y los percentiles de los años completos.
  sirve para comparar un mes con lo normal (lo pide la consigna)

el índice está en "celdas activas equivalentes a VIIRS S-NPP":
- desde que hay VIIRS (20/01/2012): las celdas de VIIRS S-NPP, tal cual
  - si la calibración tiene respaldo (v2) y S-NPP no cubre ese día: celdas de NOAA-20 * kN de la zona
- desde que hay Aqua (04/07/2002): celdas de MODIS (Terra + Aqua) * k de la zona
- antes: celdas de Terra * kT de la zona

un día está "cubierto" por un satélite si hay algún archivo descargado de ese satélite que incluya esa fecha
(aunque no tenga detecciones: eso es un 0 real). S-NPP dejó de tener datos el 02/11/2026

la banda (indice_bajo, indice_alto) es el índice * exp(-+ sd_log_anio), o sea cuánto varió el factor de un año
a otro (para NOAA-20 se usa su propia dispersión). en los días con S-NPP la banda es el mismo valor"""
import json
from datetime import date

import numpy as np
import pandas as pd

from .calibrar import conteo_diario, vigente
from .config import Region, dir_work
from .descarga import archivos_crudos, cubierto_hasta

TOTAL = "total"  # zona_id de las filas con el total de la región
FUENTE_DE_SATELITE = {"Terra": "modis", "Aqua": "modis", "SNPP": "viirs-snpp", "NOAA20": "viirs-jpss1"}


def satelites_viirs(cal: dict) -> dict:
    """{"referencia": [...], "respaldo": [...]} según la calibración (v1 no tiene respaldo)"""
    p = cal["parametros"]
    return {"referencia": p["referencia"], "respaldo": p.get("respaldo", {}).get("satelites", [])}


def ultimo_dia(r: Region, cal: dict) -> date:
    """último día que cubren los datos de VIIRS (S-NPP o el respaldo), del archivo anual o de la API.
    los días sin fuego también cuentan: si el archivo cubre el día y no hay detecciones, es un 0 real"""
    sats = satelites_viirs(cal)
    fuentes = {FUENTE_DE_SATELITE[s] for s in sats["referencia"] + sats["respaldo"]}
    return max(cubierto_hasta(r, f) for f in fuentes)


def dias_cubiertos(r: Region, satelites: list) -> set:
    """fechas que cubre algún archivo descargado de esos satélites"""
    fuentes = {FUENTE_DE_SATELITE[s] for s in satelites}
    dias = set()
    for a in archivos_crudos(r):
        if a["fuente"] in fuentes:
            dias.update(pd.date_range(a["desde"], a["hasta"], freq="D"))
    return dias


def armonizar_diario(ca: pd.DataFrame, cal: dict, zonas: list, inicio: date, fin: date,
                     cubiertos: dict | None = None) -> pd.DataFrame:
    """tabla densa zona x día con los conteos de cada sensor y el índice.
    cubiertos: {"referencia": fechas, "respaldo": fechas} que cubre cada satélite. si es None, se supone
    que S-NPP cubre todos los días (así se usaba antes de la v2)"""
    p = cal["parametros"]
    sats = satelites_viirs(cal)
    conteos = {
        "celdas_modis": conteo_diario(ca, p["modis"]),
        "celdas_terra": conteo_diario(ca, ["Terra"]),
        "celdas_viirs": conteo_diario(ca, sats["referencia"]),
        "celdas_noaa20": conteo_diario(ca, ["NOAA20"]),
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
    kn = d["zona_id"].map(factores["kN"]) if "kN" in factores else 1.0
    con_viirs = d["fecha"] >= p["inicio_viirs"]
    con_aqua = d["fecha"] >= p["inicio_aqua"]
    if cubiertos is None:
        con_snpp = con_viirs
        con_respaldo = pd.Series(False, index=d.index)
    else:
        con_snpp = con_viirs & d["fecha"].isin(cubiertos["referencia"])
        con_respaldo = con_viirs & ~con_snpp & bool(sats["respaldo"]) & d["fecha"].isin(cubiertos["respaldo"])

    # se elige la primera condición que se cumple: S-NPP, NOAA-20, MODIS (Terra + Aqua), solo Terra
    condiciones = [con_snpp, con_respaldo, con_aqua]
    d["indice"] = np.select(condiciones, [d["celdas_viirs"], kn * d["celdas_noaa20"], k * d["celdas_modis"]],
                            default=kt * d["celdas_terra"])
    d["fuente"] = np.select(condiciones, ["viirs", "noaa20_calibrado", "modis_calibrado"], default="terra_calibrado")
    sd = np.where(con_snpp, 0.0, np.where(con_respaldo, cal.get("respaldo", {}).get("dispersion", {}).get("sd_log_anio", 0.0),
                                          cal["dispersion"]["sd_log_anio"]))
    d["indice_bajo"] = d["indice"] * np.exp(-sd)
    d["indice_alto"] = d["indice"] * np.exp(sd)
    d["version_calibracion"] = cal["version"]
    return d


def mensual(diario: pd.DataFrame) -> pd.DataFrame:
    """suma por zona y mes, más el total de la región"""
    cols = ["celdas_modis", "celdas_terra", "celdas_viirs", "celdas_noaa20", "indice", "indice_bajo", "indice_alto"]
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

    sats = satelites_viirs(cal)
    cubiertos = {"referencia": dias_cubiertos(r, sats["referencia"]), "respaldo": dias_cubiertos(r, sats["respaldo"])}
    diario = armonizar_diario(ca, cal, zonas, inicio, fin, cubiertos)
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
            "dias_por_fuente": diario.drop_duplicates("fecha")["fuente"].value_counts().to_dict(),
            "filas_mensual": len(m), "indice_por_anio": anual.astype(int).to_dict()}

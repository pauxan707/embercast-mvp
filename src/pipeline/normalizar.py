"""paso 1: pasa las detecciones de MODIS y VIIRS a las mismas columnas
lee data/raw/<region>/firms/*.csv y escribe data/work/<region>/detecciones.parquet

- no se borra ninguna detección. las que no sirven quedan con estado "no_vegetacion" o "baja_confianza"
- la confianza queda en baja / nominal / alta. VIIRS ya viene así (l/n/h), MODIS viene de 0 a 100
  y lo cortamos en 30 y 80
- tipo: 0 vegetación, 1 volcán, 2 fuente fija (industria, etc), 3 en el mar. los datos NRT no traen
  esta columna, así que ahí queda vacío
- la fecha es acq_date de FIRMS, en UTC

además, al juntar todos los archivos:
- si para una fuente y un día hay más de un archivo (archivo anual, SP de la API, NRT de la API) vale el mejor
  y las detecciones de los otros quedan con estado "reemplazada"
- las detecciones sin tipo (NRT) que caen en una celda de 1 km donde el histórico tuvo fuentes fijas o en el mar
  (tipo 2 o 3) quedan con estado "fuente_fija". es la forma de filtrar industrias en los datos NRT
- la API de FIRMS devuelve un rectángulo: lo que cae fuera del país queda con estado "fuera_de_pais"
  (el archivo anual ya viene recortado por FIRMS)"""
import json

import numpy as np
import pandas as pd
import shapely

from .config import CELDA_FINA, MARGEN_PAIS, Region, dir_raw, dir_work
from .descarga import PRIORIDAD, archivos_crudos

SATELITES = {"Terra": "Terra", "T": "Terra", "Aqua": "Aqua", "A": "Aqua",
             "N": "SNPP", "N20": "NOAA20", "1": "NOAA20", "N21": "NOAA21"}

COLUMNAS = ["fecha", "hora_utc", "lat", "lon", "sensor", "satelite", "confianza", "frp",
            "scan", "track", "dia_noche", "tipo", "producto", "estado", "archivo"]
COLUMNAS_FIRMS = ["latitude", "longitude", "scan", "track", "acq_date", "acq_time", "satellite",
                  "instrument", "confidence", "version", "frp", "daynight"]


def confianza_modis(valor: pd.Series) -> pd.Series:
    """0-100 a baja / nominal / alta"""
    c = pd.to_numeric(valor, errors="coerce")
    return pd.Series(pd.cut(c, bins=[-1, 29, 79, 100], labels=["baja", "nominal", "alta"]).astype(str), index=valor.index)


def confianza_viirs(valor: pd.Series) -> pd.Series:
    return valor.str.lower().str[0].map({"l": "baja", "n": "nominal", "h": "alta"})


def normalizar(crudo: pd.DataFrame, archivo: str = "") -> pd.DataFrame:
    """recibe un csv de FIRMS (MODIS o VIIRS, SP o NRT) ya leído y lo devuelve con las columnas comunes"""
    sensor = crudo["instrument"].iloc[0] if len(crudo) else "?"
    if sensor not in ("MODIS", "VIIRS"):
        raise ValueError(f"instrumento desconocido en {archivo}: {sensor!r}")

    d = pd.DataFrame(index=crudo.index)
    d["fecha"] = pd.to_datetime(crudo["acq_date"]).dt.date
    d["hora_utc"] = crudo["acq_time"].astype(int)
    d["lat"] = crudo["latitude"].astype(float)
    d["lon"] = crudo["longitude"].astype(float)
    d["sensor"] = sensor
    d["satelite"] = crudo["satellite"].astype(str).map(SATELITES)
    if d["satelite"].isna().any():
        raise ValueError(f"satélite desconocido en {archivo}: {set(crudo['satellite'][d['satelite'].isna()])}")
    d["confianza"] = confianza_modis(crudo["confidence"]) if sensor == "MODIS" else confianza_viirs(crudo["confidence"])
    d["frp"] = pd.to_numeric(crudo["frp"], errors="coerce").fillna(0.0)
    d["scan"] = crudo["scan"].astype(float)
    d["track"] = crudo["track"].astype(float)
    d["dia_noche"] = crudo["daynight"]
    d["tipo"] = pd.to_numeric(crudo["type"], errors="coerce").astype("Int8") if "type" in crudo else pd.Series(pd.NA, index=crudo.index, dtype="Int8")
    d["producto"] = crudo["version"].astype(str).str.contains("NRT").map({True: "NRT", False: "SP"})

    # primero se marca no_vegetacion y después baja_confianza (mismo orden que en el hackatón)
    d["estado"] = "ok"
    d.loc[d["tipo"].notna() & (d["tipo"] != 0), "estado"] = "no_vegetacion"
    d.loc[(d["estado"] == "ok") & (d["confianza"] == "baja"), "estado"] = "baja_confianza"
    d["archivo"] = archivo
    return d[COLUMNAS]


def marcar_reemplazadas(det: pd.DataFrame, cobertura: pd.DataFrame) -> pd.DataFrame:
    """cobertura tiene una fila por archivo con fuente, origen, desde y hasta. para cada fuente y día
    vale el origen con mejor prioridad que cubra ese día; las detecciones de los demás se marcan"""
    dias = []
    for a in cobertura.itertuples():
        for dia in pd.date_range(a.desde, a.hasta, freq="D"):
            dias.append((a.fuente, dia.date(), PRIORIDAD[a.origen]))
    mejor = pd.DataFrame(dias, columns=["fuente", "fecha", "prioridad"]).groupby(["fuente", "fecha"])["prioridad"].min()
    det = det.copy()
    clave = pd.MultiIndex.from_arrays([det["fuente"], det["fecha"]])
    det.loc[det["origen"].map(PRIORIDAD).to_numpy() > mejor.reindex(clave).to_numpy(), "estado"] = "reemplazada"
    return det


def marcar_fuentes_fijas(det: pd.DataFrame) -> pd.DataFrame:
    """detecciones sin tipo en celdas donde el histórico tuvo detecciones de tipo 2 o 3 -> "fuente_fija" """
    det = det.copy()
    i = np.floor(det["lat"].to_numpy() / CELDA_FINA).astype(np.int64)
    j = np.floor(det["lon"].to_numpy() / CELDA_FINA).astype(np.int64)
    celda = i * 100_000 + j  # un número por celda, para comparar rápido
    fijas = set(celda[det["tipo"].isin([2, 3]).to_numpy()])
    sin_tipo = det["tipo"].isna().to_numpy() & (det["estado"] == "ok").to_numpy()
    det.loc[sin_tipo & np.isin(celda, list(fijas)), "estado"] = "fuente_fija"
    return det


def marcar_fuera_de_pais(det: pd.DataFrame, pais) -> pd.DataFrame:
    """las detecciones de la API que no caen dentro del país (más el margen) -> "fuera_de_pais" """
    det = det.copy()
    de_api = det["origen"].str.startswith("api").to_numpy()
    if de_api.any():
        zona = pais.buffer(MARGEN_PAIS)
        shapely.prepare(zona)  # acelera contains_xy cuando son muchos puntos
        dentro = shapely.contains_xy(zona, det["lon"].to_numpy(), det["lat"].to_numpy())
        det.loc[de_api & ~dentro, "estado"] = "fuera_de_pais"
    return det


def cargar_pais(r: Region):
    geo = json.loads((dir_raw(r) / "pais.geojson").read_text(encoding="utf-8"))
    return shapely.union_all([shapely.geometry.shape(f["geometry"]) for f in geo["features"]])


def correr(r: Region) -> dict:
    archivos = archivos_crudos(r)
    if not archivos:
        raise SystemExit("No hay datos crudos: correr primero `python -m src.pipeline descargar`")
    partes = []
    for a in archivos:
        crudo = pd.read_csv(a["ruta"], dtype=str)
        if len(crudo) == 0:
            continue
        faltan = set(COLUMNAS_FIRMS) - set(crudo.columns)
        if faltan:
            raise SystemExit(f"{a['ruta']} no tiene las columnas {sorted(faltan)}")
        p = normalizar(crudo, str(a["ruta"].relative_to(a["ruta"].parents[1])))
        partes.append(p.assign(fuente=a["fuente"], origen=a["origen"]))
    det = pd.concat(partes, ignore_index=True)
    cobertura = pd.DataFrame(archivos)[["fuente", "origen", "desde", "hasta"]]
    if det["origen"].str.startswith("api").any():
        det = marcar_fuera_de_pais(det, cargar_pais(r))
    det = marcar_fuentes_fijas(marcar_reemplazadas(det, cobertura))
    det = det.sort_values(["fecha", "satelite", "hora_utc", "lat", "lon"], ignore_index=True)

    salida = dir_work(r) / "detecciones.parquet"
    salida.parent.mkdir(parents=True, exist_ok=True)
    det.to_parquet(salida, index=False)

    resumen = det.groupby(["satelite", "estado"]).size().unstack(fill_value=0)
    return {"filas": len(det), "desde": det["fecha"].min(), "hasta": det["fecha"].max(),
            "por_satelite_y_estado": resumen.to_dict(orient="index")}

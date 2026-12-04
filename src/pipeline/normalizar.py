"""paso 1: pasa las detecciones de MODIS y VIIRS a las mismas columnas
lee data/raw/<region>/firms/*.csv y escribe data/work/<region>/detecciones.parquet

- no se borra ninguna detección. las que no sirven quedan con estado "no_vegetacion" o "baja_confianza"
- la confianza queda en baja / nominal / alta. VIIRS ya viene así (l/n/h), MODIS viene de 0 a 100
  y lo cortamos en 30 y 80
- tipo: 0 vegetación, 1 volcán, 2 fuente fija (industria, etc), 3 en el mar. los datos NRT no traen
  esta columna, así que ahí queda vacío
- la fecha es acq_date de FIRMS, en UTC"""
import pandas as pd

from .config import Region, dir_raw, dir_work

SATELITES = {"Terra": "Terra", "T": "Terra", "Aqua": "Aqua", "A": "Aqua",
             "N": "SNPP", "N20": "NOAA20", "1": "NOAA20", "N21": "NOAA21"}

COLUMNAS = ["fecha", "hora_utc", "lat", "lon", "sensor", "satelite", "confianza", "frp",
            "scan", "track", "dia_noche", "tipo", "producto", "estado", "archivo"]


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


def correr(r: Region) -> dict:
    archivos = sorted((dir_raw(r) / "firms").glob("*.csv"))
    if not archivos:
        raise SystemExit("No hay datos crudos: correr primero `python -m src.pipeline descargar`")
    partes = [normalizar(pd.read_csv(a, dtype=str), a.name) for a in archivos]
    det = pd.concat([p for p in partes if len(p)], ignore_index=True)
    det = det.sort_values(["fecha", "satelite", "hora_utc", "lat", "lon"], ignore_index=True)

    salida = dir_work(r) / "detecciones.parquet"
    salida.parent.mkdir(parents=True, exist_ok=True)
    det.to_parquet(salida, index=False)

    resumen = det.groupby(["satelite", "estado"]).size().unstack(fill_value=0)
    return {"filas": len(det), "desde": det["fecha"].min(), "hasta": det["fecha"].max(),
            "por_satelite_y_estado": resumen.to_dict(orient="index")}

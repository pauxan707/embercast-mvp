"""paso 2: pasa de detecciones a celdas activas
lee detecciones.parquet y las zonas, escribe celdas_activas.parquet (una fila por fecha, satélite y celda de 1 km)

contamos celdas y no detecciones porque un mismo fuego da más o menos 1 detección en MODIS (píxel de 1 km)
y varias en VIIRS (píxel de 375 m). si contamos "hubo fuego en esta celda este día" la diferencia se achica bastante

se guarda por satélite y no por sensor para poder elegir después qué juntar (Terra + Aqua, solo Terra, etc)

la celda es floor(lat / 0.01), floor(lon / 0.01), así tiene el mismo id siempre.
cada celda va a la zona que contiene su centro"""
import json

import numpy as np
import pandas as pd
import shapely

from .config import CELDA_FINA, CELDA_GRUESA, Region, dir_raw, dir_work


def indice_celda(coord: pd.Series, tam: float) -> pd.Series:
    return np.floor(coord.to_numpy() / tam).astype(np.int32)


def centro(indice, tam: float):
    return (np.asarray(indice) + 0.5) * tam


def cargar_zonas(r: Region) -> pd.DataFrame:
    geo = json.loads((dir_raw(r) / "zonas.geojson").read_text(encoding="utf-8"))
    filas = [{"zona_id": f["properties"][r.prop_id], "nombre": f["properties"][r.prop_nombre],
              "geom": shapely.geometry.shape(f["geometry"])} for f in geo["features"]]
    return pd.DataFrame(filas).sort_values("zona_id", ignore_index=True)


def asignar_zonas(celdas: pd.DataFrame, zonas: pd.DataFrame, tolerancia: float) -> pd.Series:
    """devuelve la zona de cada celda según su centro. si cae fuera de todos los polígonos (pasa en la costa
    porque los polígonos están simplificados) se usa la zona más cercana, si está a menos de tolerancia"""
    x = centro(celdas["celda_j"], CELDA_FINA)
    y = centro(celdas["celda_i"], CELDA_FINA)
    zona = np.full(len(celdas), None, dtype=object)
    for z in zonas.itertuples():
        zona[shapely.contains_xy(z.geom, x, y) & (zona == None)] = z.zona_id  # noqa: E711  (numpy compara elemento a elemento)

    sin_zona = np.where(zona == None)[0]  # noqa: E711
    if len(sin_zona):
        puntos = shapely.points(x[sin_zona], y[sin_zona])
        dist = np.stack([shapely.distance(g, puntos) for g in zonas["geom"]])  # filas = zonas, columnas = celdas
        cercana = dist.argmin(axis=0)
        ok = dist.min(axis=0) <= tolerancia
        zona[sin_zona[ok]] = zonas["zona_id"].to_numpy()[cercana[ok]]
    return pd.Series(zona, index=celdas.index, dtype="string")


def celdas_activas(det: pd.DataFrame) -> pd.DataFrame:
    """agrupa las detecciones válidas en una fila por fecha, satélite y celda"""
    d = det[det["estado"] == "ok"].copy()
    d["celda_i"] = indice_celda(d["lat"], CELDA_FINA)
    d["celda_j"] = indice_celda(d["lon"], CELDA_FINA)
    return (d.groupby(["fecha", "sensor", "satelite", "celda_i", "celda_j"], as_index=False)
             .agg(n_detecciones=("lat", "size"), frp_max=("frp", "max"), frp_suma=("frp", "sum"),
                  producto=("producto", "min")))  # "NRT" < "SP", así que si alguna detección es NRT la celda queda NRT


def correr(r: Region) -> dict:
    det = pd.read_parquet(dir_work(r) / "detecciones.parquet")
    zonas = cargar_zonas(r)
    ca = celdas_activas(det)

    # la zona depende solo de la celda, así que se calcula una vez por celda y después se junta
    unicas = ca[["celda_i", "celda_j"]].drop_duplicates(ignore_index=True)
    unicas["zona_id"] = asignar_zonas(unicas, zonas, r.tolerancia_zona)
    unicas["gruesa_i"] = np.floor(centro(unicas["celda_i"], CELDA_FINA) / CELDA_GRUESA).astype(np.int32)
    unicas["gruesa_j"] = np.floor(centro(unicas["celda_j"], CELDA_FINA) / CELDA_GRUESA).astype(np.int32)
    ca = ca.merge(unicas, on=["celda_i", "celda_j"], how="left")

    fuera = ca["zona_id"].isna()
    ca = ca[~fuera].reset_index(drop=True)
    ca.to_parquet(dir_work(r) / "celdas_activas.parquet", index=False)

    salida = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"id": z.zona_id, "nombre": z.nombre},
         "geometry": shapely.geometry.mapping(shapely.set_precision(z.geom, 0.001))}
        for z in zonas.itertuples()]}
    (dir_work(r) / "zonas.geojson").write_text(json.dumps(salida, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    return {"celdas_activas": len(ca), "fuera_de_zona_descartadas": int(fuera.sum()),
            "celdas_unicas": len(unicas), "zonas": len(zonas),
            "por_satelite": ca.groupby("satelite").size().to_dict()}

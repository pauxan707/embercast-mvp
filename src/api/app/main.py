from datetime import date, timedelta
from enum import Enum

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import store

app = FastAPI(title="EmberCast API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "https://embercast.earth"],
    allow_methods=["GET"],
)
v1 = APIRouter(prefix="/v1")


@app.exception_handler(RequestValidationError)
def error_parametros(request, exc):
    errores = []

    for error in exc.errors():
        campo = error["loc"][-1] #lista de errores
        mensaje = error["msg"]
        errores.append(f"{campo}: {mensaje}")

    return JSONResponse(
        {"detail": errores},
        status_code=400
    )

class Agrupacion(str, Enum):
    dia = "day"
    mes = "month"
    anio = "year"


FORMATO_PERIODO = {Agrupacion.dia: "%Y-%m-%d", Agrupacion.mes: "%Y-%m", Agrupacion.anio: "%Y"}


def validar_region(region: str) -> str:
    if region not in store.listar_regiones():
        raise HTTPException(404, f"Región inexistente: {region}")
    return region


def envolver(datos, region: str, tipo: str):
    meta = store.cargar(region)["meta"]
    return {"data": datos, "meta": {"data_version": meta["end"], "source": "NASA FIRMS", "kind": tipo}}
#data version cambia cuando tengamos el final, nombre de la carpeta

@v1.get("/health")
def estado():
    """estado y ultima fecha"""
    encontradas = store.listar_regiones()
    if not encontradas:
        raise HTTPException(503, "No hay datos disponibles")
    return {"status": "ok", "regions": {r: store.cargar(r)["meta"]["end"] for r in encontradas}}


@v1.get("/regions")
def regiones():
    """regiones y arma nombre, limites, lista de zonas c/id y nombre"""
    salida = []
    for r in store.listar_regiones():
        datos = store.cargar(r)
        salida.append({
            "id": r,
            "name": datos["meta"]["region"]["name"],
            "bbox": datos["meta"]["bbox"],
            "zones": [{"id": z["id"], "name": z["name"]} for z in datos["depts"]],
        })
    return {"data": salida}


@v1.get("/regions/{region}/meta")
def meta_region(region: str = Depends(validar_region)):
    """rango de fechas dde cada sensor"""
    meta = store.cargar(region)["meta"]
    inicio = date.fromisoformat(meta["start"])
    sensores = {
        "modis": {"from": meta["start"], "to": meta["end"]},
        "viirs": {"from": (inicio + timedelta(meta["viirsStart"])).isoformat(), "to": meta["end"]},
    }
    return envolver({"sensors": sensores}, region, "observed")


@v1.get("/regions/{region}/activity")
def actividad(
    region: str = Depends(validar_region),
    desde: date | None = Query(None, alias="from"),
    hasta: date | None = Query(None, alias="to"),
    agrupacion: Agrupacion = Query(Agrupacion.mes, alias="agg"),
    zona: str | None = Query(None, alias="zone"),
):
    """indice armonizado y conteos de los sensores"""
    if desde and hasta and desde > hasta:
        raise HTTPException(400, "'from' no puede ser posterior a 'to'")
    ids_zonas = [z["id"] for z in store.cargar(region)["depts"]]
    if zona and zona not in ids_zonas:
        raise HTTPException(404, f"Zona inexistente: {zona}")

    totales = {}
    for fecha, m, v, h in store.serie_diaria(region, zona):
        #saltear los dias fuera del rango pedido
        if desde and fecha < desde:
            continue
        if hasta and fecha > hasta:
            continue
        clave = fecha.strftime(FORMATO_PERIODO[agrupacion])
        if clave not in totales:
            totales[clave] = {"period": clave, "modis_cells": 0, "viirs_cells": 0, "index": 0.0}
        totales[clave]["modis_cells"] += m
        totales[clave]["viirs_cells"] += v
        totales[clave]["index"] += h

    for total in totales.values():
        total["index"] = round(total["index"], 2)
    serie = list(totales.values())
    return envolver(serie, region, "derived")

@v1.get("/regions/{region}/calibration")
def calibracion(region: str = Depends(validar_region)):
    """factores de calibracion y resultados"""
    datos = store.cargar(region)
    meta = datos["meta"]
    return envolver({
        "factor": meta["kNat"],
        "factor_terra_only": meta["kTNat"],
        "zones": [{"id": z["id"], "factor": z["k"], "factor_terra_only": z["kT"]} for z in datos["depts"]],
        "holdout": meta["holdout"],
    }, region, "derived")


app.include_router(v1)

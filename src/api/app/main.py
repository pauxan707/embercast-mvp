from datetime import date
from enum import Enum

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

from . import store

app = FastAPI(title="EmberCast API", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "https://embercast.earth"],
    allow_methods=["GET"],
)
v1 = APIRouter(prefix="/v1")

MAX_DIAS_CELDAS = 31  # para que las respuestas del mapa no sean enormes

# el pipeline guarda los valores en español, la api responde en inglés como el resto del contrato
TRADUCCION = {
    "viirs": "viirs", "noaa20_calibrado": "noaa20_calibrated", "modis_calibrado": "modis_calibrated", "terra_calibrado": "terra_calibrated", "mixto": "mixed",
    "baja": "low", "nominal": "nominal", "alta": "high",
    "ok": "ok", "no_vegetacion": "non_vegetation", "baja_confianza": "low_confidence",
    "reemplazada": "replaced", "fuente_fija": "static_source", "fuera_de_pais": "outside_country",
}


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


@app.middleware("http")
async def etag(request: Request, call_next):
    """los datos solo cambian cuando se publica una versión nueva, así que el etag sale de las versiones vigentes.
    si el navegador ya tiene esa versión, se responde 304 sin volver a mandar los datos"""
    if request.method != "GET" or not request.url.path.startswith("/v1/regions"):
        return await call_next(request)
    etiqueta = '"' + "-".join(f"{r}:{d['version']}" for r, d in sorted(store.vigentes().items())) + '"'
    if request.headers.get("if-none-match") == etiqueta:
        return Response(status_code=304, headers={"ETag": etiqueta})
    respuesta = await call_next(request)
    if respuesta.status_code == 200:
        respuesta.headers["ETag"] = etiqueta
        respuesta.headers["Cache-Control"] = "public, max-age=300"
    return respuesta


class Agrupacion(str, Enum):
    dia = "day"
    mes = "month"
    anio = "year"


class Sensor(str, Enum):
    modis = "MODIS"
    viirs = "VIIRS"


def validar_region(region: str) -> str:
    if region not in store.listar_regiones():
        raise HTTPException(404, f"Región inexistente: {region}")
    return region


def validar_zona(region: str, zona: str | None):
    if zona is None:
        return
    ids = [f["properties"]["id"] for f in store.zonas(region)["features"]]
    if zona not in ids:
        raise HTTPException(404, f"Zona inexistente: {zona}")


def validar_rango(desde, hasta):
    if desde and hasta and desde > hasta:
        raise HTTPException(400, "'from' no puede ser posterior a 'to'")


def envolver(datos, region: str, tipo: str):
    """agrega el bloque meta. kind es observed (detecciones de FIRMS), derived (índice armonizado)
    o illustrative (riesgo simulado), para que la web pueda mostrar la diferencia"""
    meta = store.meta(region)
    return {"data": datos, "meta": {"data_version": meta["version"], "generated": meta["generado"],
                                    "source": meta["fuente"], "kind": tipo}}


@v1.get("/health")
def estado():
    """estado del servicio y versión vigente de cada región"""
    vigentes = store.vigentes()
    if not vigentes:
        raise HTTPException(503, "No hay datos publicados")
    return {"status": "ok", "regions": {r: {"version": d["version"], "until": d["hasta"]} for r, d in sorted(vigentes.items())}}


@v1.get("/regions")
def regiones():
    """regiones con nombre, limites y lista de zonas"""
    salida = []
    for r in store.listar_regiones():
        meta = store.meta(r)
        lat_min, lat_max, lon_min, lon_max = meta["bbox"]
        salida.append({
            "id": r,
            "name": meta["nombre"],
            "bbox": {"lat_min": lat_min, "lat_max": lat_max, "lon_min": lon_min, "lon_max": lon_max},
            "zones": [{"id": f["properties"]["id"], "name": f["properties"]["nombre"]} for f in store.zonas(r)["features"]],
        })
    return {"data": salida}


@v1.get("/regions/{region}/meta")
def meta_region(region: str = Depends(validar_region)):
    """rango de fechas de cada satélite y de la serie armonizada"""
    meta = store.meta(region)
    return envolver({
        "from": meta["desde"], "to": meta["hasta"],
        # desde esta fecha los datos son NRT (casi tiempo real): FIRMS los reprocesa después y pueden cambiar
        "preliminary_from": meta.get("preliminar_desde"),
        "satellites": {s: {"from": d["desde"], "to": d["hasta"], "detections": d["detecciones_validas"]}
                       for s, d in meta["satelites"].items()},
        "calibration": meta["calibracion"]["version"],
    }, region, "observed")


@v1.get("/regions/{region}/zones")
def zonas(region: str = Depends(validar_region)):
    """límites de las zonas en geojson, para el mapa"""
    return store.zonas(region)


@v1.get("/regions/{region}/activity")
def actividad(
    region: str = Depends(validar_region),
    desde: date | None = Query(None, alias="from"),
    hasta: date | None = Query(None, alias="to"),
    agrupacion: Agrupacion = Query(Agrupacion.mes, alias="agg"),
    zona: str | None = Query(None, alias="zone"),
):
    """indice armonizado (con su banda) y conteos de los sensores. sin zone es el total de la región"""
    validar_rango(desde, hasta)
    validar_zona(region, zona)
    meta = store.meta(region)
    desde = desde or date.fromisoformat(meta["desde"])
    hasta = hasta or date.fromisoformat(meta["hasta"])
    serie = store.actividad(region, desde, hasta, agrupacion.value, zona)
    for fila in serie:
        fila["source"] = TRADUCCION[fila["source"]]
    return envolver(serie, region, "derived")


@v1.get("/regions/{region}/climatology")
def climatologia(region: str = Depends(validar_region), zona: str | None = Query(None, alias="zone")):
    """para cada mes del año: mediana, percentiles 25 y 75, media, mínimo y máximo del índice mensual.
    sirve para comparar un mes con lo normal"""
    validar_zona(region, zona)
    return envolver(store.climatologia(region, zona or "total"), region, "derived")


def nivel(indice, p25, p75, maximo):
    """compara un valor con lo normal: low (debajo del percentil 25), normal, high (arriba del 75)
    o record (arriba del máximo histórico)"""
    if indice > maximo:
        return "record"
    if indice > p75:
        return "high"
    if indice < p25:
        return "low"
    return "normal"


@v1.get("/regions/{region}/zones/summary")
def resumen_zonas(region: str = Depends(validar_region), mes: str = Query(..., alias="month", pattern=r"^\d{4}-\d{2}$")):
    """para cada zona, la actividad de un mes (AAAA-MM) frente a lo normal para ese mes del año.
    si el mes todavía no terminó, lo normal se escala por la parte del mes que hay (partial: true)"""
    nombres = {f["properties"]["id"]: f["properties"]["nombre"] for f in store.zonas(region)["features"]}
    filas = store.resumen_zonas(region, mes)
    if not filas:
        raise HTTPException(404, f"No hay datos para {mes}")
    salida = []
    for f in filas:
        fraccion = f["days"] / f["days_in_month"]
        normal = {k: round(f[k] * fraccion, 2) for k in ("median", "p25", "p75", "max")}
        salida.append({
            "zone": f["zone"], "name": nombres.get(f["zone"], "Total"), "index": f["index"],
            **normal, "partial": f["days"] < f["days_in_month"],
            "ratio": round(f["index"] / normal["median"], 2) if normal["median"] > 0 else None,
            "level": nivel(f["index"], normal["p25"], normal["p75"], normal["max"]),
        })
    return envolver(salida, region, "derived")


@v1.get("/regions/{region}/zones/climatology")
def climatologia_zonas(region: str = Depends(validar_region), mes: int = Query(..., alias="month", ge=1, le=12)):
    """lo típico de cada zona en un mes del año, ordenado de menos a más actividad (para el planificador)"""
    nombres = {f["properties"]["id"]: f["properties"]["nombre"] for f in store.zonas(region)["features"]}
    filas = store.climatologia_zonas(region, mes)
    for f in filas:
        f["name"] = nombres.get(f["zone"], f["zone"])
    return envolver(filas, region, "derived")


@v1.get("/regions/{region}/cells")
def celdas(
    region: str = Depends(validar_region),
    dia: date | None = Query(None, alias="date"),
    desde: date | None = Query(None, alias="from"),
    hasta: date | None = Query(None, alias="to"),
    bbox: str | None = Query(None, description="lon_min,lat_min,lon_max,lat_max"),
):
    """celdas activas de 1 km en geojson, para una fecha (date) o un rango corto (from y to, hasta 31 días)"""
    if dia:
        desde = hasta = dia
    if not (desde and hasta):
        raise HTTPException(400, "Hay que indicar 'date' o 'from' y 'to'")
    validar_rango(desde, hasta)
    if (hasta - desde).days + 1 > MAX_DIAS_CELDAS:
        raise HTTPException(400, f"El rango no puede superar {MAX_DIAS_CELDAS} días")
    caja = None
    if bbox:
        try:
            caja = [float(x) for x in bbox.split(",")]
            assert len(caja) == 4
        except (ValueError, AssertionError):
            raise HTTPException(400, "bbox tiene que ser lon_min,lat_min,lon_max,lat_max")

    features = []
    for c in store.celdas(region, desde, hasta, caja):
        lat0, lon0 = c["celda_i"] * 0.01, c["celda_j"] * 0.01
        features.append({
            "type": "Feature",
            "geometry": {"type": "Polygon", "coordinates": [[
                [round(lon0, 2), round(lat0, 2)], [round(lon0 + 0.01, 2), round(lat0, 2)],
                [round(lon0 + 0.01, 2), round(lat0 + 0.01, 2)], [round(lon0, 2), round(lat0 + 0.01, 2)],
                [round(lon0, 2), round(lat0, 2)]]]},
            "properties": {"date": c["fecha"].isoformat(), "zone": c["zona_id"], "satellites": c["satelites"],
                           "detections": c["detecciones"], "frp_max": c["frp_max"]},
        })
    return envolver({"type": "FeatureCollection", "features": features}, region, "observed")


@v1.get("/regions/{region}/detections")
def detecciones(
    region: str = Depends(validar_region),
    dia: date = Query(..., alias="date"),
    sensor: Sensor | None = Query(None),
):
    """detecciones originales de FIRMS de un día, para comparar con el resultado armonizado.
    incluye las descartadas, con el motivo en status"""
    features = [{
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [d["lon"], d["lat"]]},
        "properties": {"time_utc": f"{d['hora_utc']:04d}", "sensor": d["sensor"], "satellite": d["satelite"],
                       "confidence": TRADUCCION[d["confianza"]], "frp": d["frp"], "status": TRADUCCION[d["estado"]]},
    } for d in store.detecciones(region, dia, sensor.value if sensor else None)]
    return envolver({"type": "FeatureCollection", "features": features}, region, "observed")


@v1.get("/regions/{region}/calibration")
def calibracion(region: str = Depends(validar_region)):
    """factores de calibracion, dispersión y resultados de las validaciones"""
    cal = store.calibracion(region)
    return envolver({
        "version": cal["version"],
        "description": cal["parametros"]["descripcion"],
        "factor": cal["factor_nacional"]["modis"],
        "factor_terra_only": cal["factor_nacional"]["terra"],
        "uncertainty_sd_log": cal["dispersion"]["sd_log_anio"],
        "yearly_ratio": cal["dispersion"]["cociente_por_anio"],
        "zones": [{"id": z["zona_id"], "factor": z["k"], "factor_terra_only": z["kT"]} for z in cal["zonas"]],
        "validation": cal["validaciones"],
    }, region, "derived")


@v1.get("/runs/latest")
def ultima_corrida():
    """última corrida del pipeline, haya publicado o no"""
    corrida = store.ultima_corrida()
    if corrida is None:
        raise HTTPException(404, "Todavía no hubo corridas")
    return {"data": corrida}


app.include_router(v1)

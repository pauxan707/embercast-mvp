"""unico modulo que sabe donde y como se guardan los datos.
lee la versión vigente de cada región (releases/actual.json) y consulta los parquet con duckdb.
la api nunca recalcula nada, solo lee lo que publicó el pipeline.
si están las variables R2_*, antes trae los datos del bucket (ver sincronizar.py)"""
import json
import os
import threading
from functools import lru_cache
from pathlib import Path

import duckdb

from . import sincronizar



def _dir_data(archivo=__file__) -> Path:
    """carpeta de datos: DATA_DIR si está definida (en el contenedor es /tmp/data), si no <raiz del repo>/data.
    ojo: no usar os.getenv("DATA_DIR", <ruta del repo>) porque python calcula la ruta del repo igual, y en el
    contenedor (/srv/app/store.py) no hay tres carpetas arriba: eso hacía fallar el arranque en Cloud Run"""
    if os.getenv("DATA_DIR"):
        return Path(os.environ["DATA_DIR"])
    return Path(archivo).resolve().parents[3] / "data"


DIR_RELEASES = _dir_data() / "releases"

_con = duckdb.connect()  # base en memoria, solo la usamos para leer parquet
_lock = threading.Lock()
_actual = {"mtime": None, "datos": {}}


def vigentes() -> dict:
    """contenido de actual.json. se vuelve a leer solo si el archivo cambió,
    así cuando el pipeline publica una versión nueva la api la toma sin reiniciar"""
    sincronizar.quizas_sincronizar(DIR_RELEASES)  # en Cloud Run trae la versión vigente desde R2
    ruta = DIR_RELEASES / "actual.json"
    if not ruta.exists():
        return {}
    mtime = ruta.stat().st_mtime
    with _lock:
        if mtime != _actual["mtime"]:
            _actual["datos"] = json.loads(ruta.read_text(encoding="utf-8"))
            _actual["mtime"] = mtime
        return _actual["datos"]


def listar_regiones() -> list:
    return sorted(vigentes())


def version(region: str) -> str:
    return vigentes()[region]["version"]


def _carpeta(region: str) -> Path:
    return DIR_RELEASES / version(region) / region


def _tabla(region: str, nombre: str) -> str:
    """ruta del parquet como texto para usar en el FROM de duckdb"""
    return str(_carpeta(region) / f"{nombre}.parquet")


def consultar(sql: str, parametros: list | None = None) -> list[dict]:
    """corre una consulta y devuelve una lista de diccionarios (una por fila).
    cada consulta usa su propio cursor porque la api atiende varios pedidos a la vez"""
    cur = _con.cursor()
    try:
        res = cur.execute(sql, parametros or [])
        columnas = [c[0] for c in res.description]
        return [dict(zip(columnas, fila)) for fila in res.fetchall()]
    finally:
        cur.close()


# archivos json chicos. el cache es por versión, así cuando cambia la versión se leen de nuevo
@lru_cache(maxsize=32)
def _json(region: str, ver: str, archivo: str) -> dict:
    return json.loads((DIR_RELEASES / ver / region / archivo).read_text(encoding="utf-8"))


def meta(region: str) -> dict:
    return _json(region, version(region), "meta.json")


def zonas(region: str) -> dict:
    """geojson con los límites de las zonas"""
    return _json(region, version(region), "zonas.geojson")


def calibracion(region: str) -> dict:
    return _json(region, version(region), "calibracion.json")


# consultas
FORMATO_PERIODO = {"day": "%Y-%m-%d", "month": "%Y-%m", "year": "%Y"}


def actividad(region, desde, hasta, agrupacion, zona=None) -> list[dict]:
    """índice armonizado y conteos por día, mes o año. sin zona es el total de la región"""
    filtros, parametros = ["fecha >= ?", "fecha <= ?"], [desde, hasta]
    if zona:
        filtros.append("zona_id = ?")
        parametros.append(zona)
    # el formato sale de un diccionario fijo, no de lo que manda el usuario, así que se puede meter en el sql
    formato = FORMATO_PERIODO[agrupacion]
    return consultar(f"""
        select strftime(fecha, '{formato}') as period,
               sum(celdas_modis)::int as modis_cells,
               sum(celdas_viirs)::int as viirs_cells,
               round(sum(indice), 2) as index,
               round(sum(indice_bajo), 2) as index_low,
               round(sum(indice_alto), 2) as index_high,
               case when count(distinct fuente) = 1 then any_value(fuente) else 'mixto' end as source
        from read_parquet('{_tabla(region, "armonizado_diario")}')
        where {" and ".join(filtros)}
        group by period order by period""", parametros)


def climatologia(region, zona) -> list[dict]:
    return consultar(f"""
        select mes_del_anio as month, round(mediana, 2) as median, round(p25, 2) as p25, round(p75, 2) as p75,
               round(media, 2) as mean, round(minimo, 2) as min, round(maximo, 2) as max, anios as years,
               desde as years_from, hasta as years_to
        from read_parquet('{_tabla(region, "climatologia_mensual")}')
        where zona_id = ? order by month""", [zona])


def celdas(region, desde, hasta, bbox=None) -> list[dict]:
    """celdas activas de 1 km entre dos fechas. si la vio más de un satélite el mismo día queda una sola fila"""
    filtros, parametros = ["fecha >= ?", "fecha <= ?"], [desde, hasta]
    if bbox:
        lon_min, lat_min, lon_max, lat_max = bbox
        filtros.append("celda_j >= floor(? / 0.01) and celda_j <= floor(? / 0.01) and celda_i >= floor(? / 0.01) and celda_i <= floor(? / 0.01)")
        parametros += [lon_min, lon_max, lat_min, lat_max]
    return consultar(f"""
        select fecha, celda_i, celda_j, zona_id,
               list(distinct satelite order by satelite) as satelites,
               sum(n_detecciones)::int as detecciones, max(frp_max) as frp_max
        from read_parquet('{_tabla(region, "celdas_activas")}')
        where {" and ".join(filtros)}
        group by fecha, celda_i, celda_j, zona_id order by fecha, celda_i, celda_j""", parametros)


def detecciones(region, fecha, sensor=None) -> list[dict]:
    """detecciones originales de FIRMS de un día, también las que se descartaron (con el motivo)"""
    filtros, parametros = ["fecha = ?"], [fecha]
    if sensor:
        filtros.append("sensor = ?")
        parametros.append(sensor)
    return consultar(f"""
        select fecha, hora_utc, lat, lon, sensor, satelite, confianza, frp, estado
        from read_parquet('{_tabla(region, "detecciones")}')
        where {" and ".join(filtros)} order by hora_utc, lat, lon""", parametros)


def ultima_corrida() -> dict | None:
    ruta = DIR_RELEASES / "corridas.jsonl"
    if not ruta.exists():
        return None
    lineas = ruta.read_text(encoding="utf-8").strip().splitlines()
    return json.loads(lineas[-1]) if lineas else None


def resumen_zonas(region, mes) -> list[dict]:
    """para cada zona: índice de un mes (AAAA-MM) y lo normal para ese mes del año (de la climatología).
    si el mes no está completo, lo normal se escala por la fracción de días que hay"""
    return consultar(f"""
        select m.zona_id as zone, round(m.indice, 2) as index, m.dias as days,
               extract(day from last_day(strptime(m.mes || '-01', '%Y-%m-%d')))::int as days_in_month,
               round(c.mediana, 2) as median, round(c.p25, 2) as p25, round(c.p75, 2) as p75, round(c.maximo, 2) as max
        from read_parquet('{_tabla(region, "armonizado_mensual")}') m
        join read_parquet('{_tabla(region, "climatologia_mensual")}') c
          on c.zona_id = m.zona_id and c.mes_del_anio = m.mes_del_anio
        where m.mes = ? order by m.zona_id""", [mes])


def climatologia_zonas(region, mes_del_anio) -> list[dict]:
    """lo típico de cada zona en un mes del año (sin el total de la región)"""
    return consultar(f"""
        select zona_id as zone, round(mediana, 2) as median, round(p25, 2) as p25, round(p75, 2) as p75,
               round(media, 2) as mean, anios as years
        from read_parquet('{_tabla(region, "climatologia_mensual")}')
        where mes_del_anio = ? and zona_id != 'total' order by median, zona_id""", [mes_del_anio])

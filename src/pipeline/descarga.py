"""paso 0: baja los datos crudos a data/raw/<region>/

- focos de FIRMS, de dos lugares:
  - archivo anual por país (firms/<fuente>_<año>.csv). no necesita clave, pero un año aparece recién
    cuando FIRMS lo publica (si da 404 se saltea)
  - API de FIRMS por área (firms_api/<fuente>/<SP|NRT>_<desde>_<hasta>.csv), para lo que todavía no está
    en el archivo anual. necesita la variable de entorno MAP_KEY. se pide de a 5 días como máximo.
    la API por país de FIRMS está deshabilitada, así que se pide el rectángulo de la región y normalizar
    descarta lo que cae fuera del país (con el contorno de pais.geojson)
- límites de las zonas (zonas.geojson, simplificado) y del país (pais.geojson, en alta resolución, para
  recortar los datos de la API): geoBoundaries (licencia ODbL, OpenStreetMap)

el nombre de cada archivo dice qué fechas cubre. normalizar usa eso para decidir qué dato vale cuando
hay más de uno para el mismo día (archivo anual > SP de la API > NRT de la API)

en manifiesto.json queda la url, el tamaño, el sha256 y la fecha de cada archivo,
para saber con qué datos se hizo cada versión"""
import csv
import hashlib
import io
import json
import os
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

from .config import Region, dir_raw

BASE_FIRMS = "https://firms.modaps.eosdis.nasa.gov/data/country"
BASE_API = "https://firms.modaps.eosdis.nasa.gov/api"
CABECERAS = {"User-Agent": "embercast-pipeline/0.1"}
DIAS_POR_PEDIDO = 5     # máximo que acepta la API de FIRMS
DIAS_NRT_RECIENTES = 7  # los NRT de la última semana se vuelven a bajar, porque FIRMS los sigue completando

# orden de preferencia cuando dos archivos cubren el mismo día (menor = mejor)
PRIORIDAD = {"archivo": 0, "api_sp": 1, "api_nrt": 2}


def _bajar(url: str, destino) -> dict:
    req = urllib.request.Request(url, headers=CABECERAS)
    tmp = destino.with_suffix(destino.suffix + ".part")
    with urllib.request.urlopen(req, timeout=300) as resp, open(tmp, "wb") as f:
        f.write(resp.read())
    tmp.replace(destino)  # se baja a un .part y se renombra al final, así nunca queda un archivo a medias
    return _info(url, destino)


def _info(url, destino) -> dict:
    contenido = destino.read_bytes()
    return {
        "url": url,
        "bytes": len(contenido),
        "sha256": hashlib.sha256(contenido).hexdigest(),
        "descargado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


# ----------------------------------------------------------------- qué cubre cada archivo
def archivos_crudos(r: Region) -> list[dict]:
    """todos los csv de FIRMS descargados, con la fuente, el origen y las fechas que cubren"""
    raiz = dir_raw(r)
    archivos = []
    for ruta in sorted((raiz / "firms").glob("*.csv")):
        fuente, anio = ruta.stem.rsplit("_", 1)
        archivos.append({"ruta": ruta, "fuente": fuente, "origen": "archivo",
                         "desde": date(int(anio), 1, 1), "hasta": date(int(anio), 12, 31)})
    for ruta in sorted((raiz / "firms_api").glob("*/*.csv")):
        producto, desde, hasta = ruta.stem.split("_")
        archivos.append({"ruta": ruta, "fuente": ruta.parent.name, "origen": "api_" + producto.lower(),
                         "desde": date.fromisoformat(desde), "hasta": date.fromisoformat(hasta)})
    return archivos


def cubierto_hasta(r: Region, fuente: str, origenes=("archivo", "api_sp", "api_nrt")) -> date | None:
    """último día que cubren los archivos de una fuente (opcionalmente solo de algunos orígenes)"""
    fechas = [a["hasta"] for a in archivos_crudos(r) if a["fuente"] == fuente and a["origen"] in origenes]
    return max(fechas) if fechas else None


# ----------------------------------------------------------------- archivo anual
def archivos_anuales(r: Region, hasta_anio: int):
    """todos los archivos anuales que podrían existir: (fuente, año, url, destino)"""
    carpeta = dir_raw(r) / "firms"
    for fuente in r.fuentes:
        for anio in range(fuente.desde, hasta_anio + 1):
            nombre = f"{fuente.nombre}_{anio}_{r.pais_firms}.csv"
            yield fuente.nombre, anio, f"{BASE_FIRMS}/{fuente.nombre}/{anio}/{nombre}", carpeta / f"{fuente.nombre}_{anio}.csv"


def descargar_anuales(r: Region, manifiesto: dict, forzar: bool) -> dict:
    (dir_raw(r) / "firms").mkdir(parents=True, exist_ok=True)

    def tarea(item):
        fuente, anio, url, destino = item
        clave = destino.name
        if destino.exists() and not forzar:
            return clave, manifiesto.get(clave, {"url": url}), "en caché"
        for intento in range(3):
            try:
                return clave, _bajar(url, destino), "descargado"
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    return clave, None, "no publicado"
                error = e
            except Exception as e:  # noqa: BLE001  error de red, se reintenta
                error = e
        return clave, None, f"FALLÓ: {error}"

    resumen = {}
    with ThreadPoolExecutor(6) as ex:
        for clave, info, estado in ex.map(tarea, archivos_anuales(r, date.today().year)):
            if estado != "en caché":
                resumen[clave] = estado
            if info:
                manifiesto[clave] = info
    return resumen


# ----------------------------------------------------------------- API de FIRMS
def disponibilidad(clave: str) -> dict:
    """hasta qué fecha tiene datos cada producto de la API, ej {"VIIRS_SNPP_SP": (min, max), ...}"""
    url = f"{BASE_API}/data_availability/csv/{clave}/all"
    with urllib.request.urlopen(urllib.request.Request(url, headers=CABECERAS), timeout=60) as resp:
        texto = resp.read().decode()
    if not texto.startswith("data_id"):
        raise RuntimeError(f"respuesta inesperada de FIRMS: {texto[:100]!r}")
    return {f["data_id"]: (date.fromisoformat(f["min_date"]), date.fromisoformat(f["max_date"]))
            for f in csv.DictReader(io.StringIO(texto))}


def tramos(desde: date, hasta: date, dias=DIAS_POR_PEDIDO):
    """parte [desde, hasta] en tramos de a lo sumo `dias` días, siempre con los mismos cortes
    (cada 5 días contando desde `desde`), así el mismo tramo tiene siempre el mismo nombre de archivo"""
    while desde <= hasta:
        fin = min(desde + timedelta(days=dias - 1), hasta)
        yield desde, fin
        desde += timedelta(days=dias)


def pedidos_api(r: Region, disp: dict, hoy: date) -> list[dict]:
    """qué tramos hay que pedir a la API para cada fuente: SP desde donde termina el archivo anual
    hasta donde llega el SP, y NRT de ahí en adelante"""
    pedidos = []
    for fuente in r.fuentes:
        anual = cubierto_hasta(r, fuente.nombre, origenes=("archivo",))
        inicio = anual + timedelta(days=1) if anual else date(fuente.desde, 1, 1)
        sp = disp.get(f"{fuente.api}_SP")
        nrt = disp.get(f"{fuente.api}_NRT")
        fin_sp = min(sp[1], hoy) if sp else inicio - timedelta(days=1)
        for producto, desde, hasta in [("SP", inicio, fin_sp),
                                       ("NRT", max(inicio, fin_sp + timedelta(days=1)), min(nrt[1], hoy) if nrt else fin_sp)]:
            for a, b in tramos(desde, hasta):
                pedidos.append({"fuente": fuente.nombre, "api": f"{fuente.api}_{producto}", "producto": producto,
                                "desde": a, "hasta": b,
                                "rehacer": producto == "NRT" and b >= hoy - timedelta(days=DIAS_NRT_RECIENTES)})
    return pedidos


def descargar_api(r: Region, manifiesto: dict, forzar: bool, hoy: date | None = None) -> dict:
    clave = os.getenv("MAP_KEY")
    if not clave:
        return {"api": "sin MAP_KEY, no se bajan datos posteriores al archivo anual"}
    hoy = hoy or date.today()
    raiz = dir_raw(r) / "firms_api"
    pedidos = pedidos_api(r, disponibilidad(clave), hoy)

    def tarea(p):
        carpeta = raiz / p["fuente"]
        carpeta.mkdir(parents=True, exist_ok=True)
        destino = carpeta / f"{p['producto']}_{p['desde']}_{p['hasta']}.csv"
        nombre = f"firms_api/{p['fuente']}/{destino.name}"
        if destino.exists() and not (forzar or p["rehacer"]):
            return nombre, "en caché"
        dias = (p["hasta"] - p["desde"]).days + 1
        lat_min, lat_max, lon_min, lon_max = r.bbox
        area = f"{lon_min},{lat_min},{lon_max},{lat_max}"  # oeste, sur, este, norte
        url = f"{BASE_API}/area/csv/{clave}/{p['api']}/{area}/{dias}/{p['desde']}"
        for intento in range(3):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=CABECERAS), timeout=120) as resp:
                    texto = resp.read().decode()
                # la API devuelve 200 también cuando hay un error (clave inválida, límite de pedidos)
                if not texto.startswith("latitude"):
                    raise RuntimeError(f"FIRMS respondió: {texto[:100]!r}")
                destino.write_text(texto)
                manifiesto[nombre] = _info(url.replace(clave, "<MAP_KEY>"), destino)  # la clave no se guarda
                return nombre, "descargado"
            except Exception as e:  # noqa: BLE001
                error = e
        return nombre, f"FALLÓ: {str(error).replace(clave, '<MAP_KEY>')}"

    resumen = {}
    with ThreadPoolExecutor(3) as ex:
        for nombre, estado in ex.map(tarea, pedidos):
            if estado != "en caché":
                resumen[nombre] = estado

    # si un tramo cambió de tamaño (el último crece todos los días) o pasó de NRT a SP, el archivo
    # viejo queda de más: se borra todo lo que no corresponde a un pedido de esta corrida
    vigentes = {f"{p['producto']}_{p['desde']}_{p['hasta']}.csv" for p in pedidos}
    for ruta in raiz.glob("*/*.csv"):
        if ruta.name not in vigentes:
            ruta.unlink()
            manifiesto.pop(f"firms_api/{ruta.parent.name}/{ruta.name}", None)
    return resumen


# ----------------------------------------------------------------- todo junto
def descargar(r: Region, forzar: bool = False) -> dict:
    raiz = dir_raw(r)
    raiz.mkdir(parents=True, exist_ok=True)
    ruta_manifiesto = raiz / "manifiesto.json"
    manifiesto = json.loads(ruta_manifiesto.read_text()) if ruta_manifiesto.exists() else {}

    resumen = descargar_anuales(r, manifiesto, forzar)
    resumen.update(descargar_api(r, manifiesto, forzar))

    # límites: las zonas simplificadas (alcanza para asignar celdas) y el país en alta resolución
    # (para recortar los datos de la API por área)
    for nombre, nivel, version in [("zonas.geojson", r.nivel_zonas, "simplifiedGeometryGeoJSON"),
                                   ("pais.geojson", "ADM0", "gjDownloadURL")]:
        destino = raiz / nombre
        if destino.exists() and not forzar:
            continue
        api = f"https://www.geoboundaries.org/api/current/gbOpen/{r.iso3}/{nivel}/"
        with urllib.request.urlopen(urllib.request.Request(api, headers=CABECERAS), timeout=60) as resp:
            meta = json.load(resp)
        info = _bajar(meta[version], destino)
        info["licencia"] = meta.get("boundaryLicense")
        manifiesto[nombre] = info
        resumen[nombre] = "descargado"

    ruta_manifiesto.write_text(json.dumps(manifiesto, indent=1, sort_keys=True))
    fallas = {k: v for k, v in resumen.items() if str(v).startswith("FALLÓ")}
    if fallas:
        # se muestran algunas con el motivo, para saber qué pasó sin tener que adivinar
        ejemplos = "\n".join(f"  {k}: {v}" for k, v in list(fallas.items())[:5])
        raise SystemExit(f"fallaron {len(fallas)} descargas, por ejemplo:\n{ejemplos}")
    return resumen

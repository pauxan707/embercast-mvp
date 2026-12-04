"""paso 0: baja los datos crudos a data/raw/<region>/

- focos de FIRMS: archivo anual por país, no necesita clave. si un año todavía no está publicado da 404 y se saltea
- límites de las zonas: geoBoundaries (licencia ODbL, OpenStreetMap)

en manifiesto.json queda la url, el tamaño, el sha256 y la fecha de cada archivo,
para saber con qué datos se hizo cada versión"""
import hashlib
import json
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone

from .config import Region, dir_raw

BASE_FIRMS = "https://firms.modaps.eosdis.nasa.gov/data/country"
CABECERAS = {"User-Agent": "embercast-pipeline/0.1"}


def _bajar(url: str, destino) -> dict:
    req = urllib.request.Request(url, headers=CABECERAS)
    tmp = destino.with_suffix(destino.suffix + ".part")
    with urllib.request.urlopen(req, timeout=300) as resp, open(tmp, "wb") as f:
        f.write(resp.read())
    tmp.replace(destino)  # se baja a un .part y se renombra al final, así nunca queda un archivo a medias
    contenido = destino.read_bytes()
    return {
        "url": url,
        "bytes": len(contenido),
        "sha256": hashlib.sha256(contenido).hexdigest(),
        "descargado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def archivos_firms(r: Region, hasta_anio: int):
    """todos los archivos anuales que podrían existir: (fuente, año, url, destino)"""
    carpeta = dir_raw(r) / "firms"
    for fuente in r.fuentes:
        for anio in range(fuente.desde, hasta_anio + 1):
            nombre = f"{fuente.nombre}_{anio}_{r.pais_firms}.csv"
            yield fuente.nombre, anio, f"{BASE_FIRMS}/{fuente.nombre}/{anio}/{nombre}", carpeta / f"{fuente.nombre}_{anio}.csv"


def descargar(r: Region, forzar: bool = False) -> dict:
    raiz = dir_raw(r)
    (raiz / "firms").mkdir(parents=True, exist_ok=True)
    ruta_manifiesto = raiz / "manifiesto.json"
    manifiesto = json.loads(ruta_manifiesto.read_text()) if ruta_manifiesto.exists() else {}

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
        for clave, info, estado in ex.map(tarea, archivos_firms(r, date.today().year)):
            resumen[clave] = estado
            if info:
                manifiesto[clave] = info

    # límites de las zonas
    destino = raiz / "zonas.geojson"
    if not destino.exists() or forzar:
        api = f"https://www.geoboundaries.org/api/current/gbOpen/{r.iso3}/{r.nivel_zonas}/"
        with urllib.request.urlopen(urllib.request.Request(api, headers=CABECERAS), timeout=60) as resp:
            meta = json.load(resp)
        info = _bajar(meta["simplifiedGeometryGeoJSON"], destino)
        info["licencia"] = meta.get("boundaryLicense")
        manifiesto[destino.name] = info
        resumen[destino.name] = "descargado"

    ruta_manifiesto.write_text(json.dumps(manifiesto, indent=1, sort_keys=True))
    return resumen

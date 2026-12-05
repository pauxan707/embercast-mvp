"""paso 5: controla los resultados y, si están bien, los publica como una versión nueva

1. copia todo lo que necesita la API a una carpeta temporal releases/_nueva_<version>/<region>/
2. corre los controles. si alguno falla, la carpeta se mueve a releases/_fallidas/ y no se publica nada
3. si pasan, la carpeta se renombra a releases/<version>/ y recién ahí se actualiza releases/actual.json
4. cada corrida (buena o mala) queda anotada en releases/corridas.jsonl

la API solo mira actual.json, entonces si algo falla sigue sirviendo la versión anterior.
con varias regiones, actual.json tiene la versión vigente de cada una.
cuando estemos en serverless, este mismo paso va a subir la carpeta al bucket y escribir actual.json al final"""
import json
import shutil
from datetime import datetime, timedelta, timezone

import pandas as pd

from .armonizar import FUENTE_DE_SATELITE, TOTAL
from .config import Region, dir_calibracion, dir_releases, dir_work
from .descarga import cubierto_hasta

ARCHIVOS = ["armonizado_diario.parquet", "armonizado_mensual.parquet", "climatologia_mensual.parquet",
            "celdas_activas.parquet", "detecciones.parquet", "zonas.geojson"]

MAX_CAMBIO_HISTORICO = 0.05  # cuánto puede cambiar el total de fechas ya publicadas (5 %)


# controles: cada uno devuelve una lista de problemas (vacía si está todo bien)
def control_fechas_completas(diario: pd.DataFrame) -> list:
    problemas = []
    dias = pd.date_range(diario["fecha"].min(), diario["fecha"].max(), freq="D")
    for zona, d in diario.groupby("zona_id"):
        if d["fecha"].duplicated().any():
            problemas.append(f"{zona}: fechas repetidas")
        faltan = dias.difference(d["fecha"])
        if len(faltan):
            problemas.append(f"{zona}: faltan {len(faltan)} días (por ejemplo {faltan[0].date()})")
    return problemas


def control_valores(diario: pd.DataFrame) -> list:
    problemas = []
    for col in ["celdas_modis", "celdas_terra", "celdas_viirs", "celdas_noaa20", "indice", "indice_bajo", "indice_alto"]:
        if diario[col].isna().any():
            problemas.append(f"{col} tiene valores vacíos")
        if (diario[col] < 0).any():
            problemas.append(f"{col} tiene valores negativos")
    if (diario["indice_bajo"] > diario["indice"]).any() or (diario["indice"] > diario["indice_alto"]).any():
        problemas.append("la banda no contiene al índice")
    viirs = diario[diario["fuente"] == "viirs"]
    if (viirs["indice"] != viirs["celdas_viirs"]).any():
        problemas.append("en días con VIIRS el índice no es igual a las celdas de VIIRS")
    return problemas


def control_zonas(diario: pd.DataFrame, zonas_geojson: dict) -> list:
    esperadas = {f["properties"]["id"] for f in zonas_geojson["features"]}
    encontradas = set(diario["zona_id"])
    problemas = []
    if esperadas - encontradas:
        problemas.append(f"zonas sin datos: {sorted(esperadas - encontradas)}")
    if encontradas - esperadas:
        problemas.append(f"zonas que no están en el geojson: {sorted(encontradas - esperadas)}")
    return problemas


def control_mensual(diario: pd.DataFrame, mensual: pd.DataFrame) -> list:
    """el total mensual tiene que dar lo mismo que sumar el diario"""
    total = mensual.loc[mensual["zona_id"] == TOTAL, "indice"].sum()
    if abs(total - diario["indice"].sum()) > 1e-6 * max(total, 1):
        return [f"el mensual ({total:.1f}) no coincide con el diario ({diario['indice'].sum():.1f})"]
    return []


def control_contra_anterior(diario: pd.DataFrame, anterior: pd.DataFrame | None) -> list:
    """compara con la versión publicada: la última fecha no puede ir para atrás y el histórico no puede cambiar mucho"""
    if anterior is None:
        return []
    problemas = []
    if diario["fecha"].max() < anterior["fecha"].max():
        problemas.append(f"la última fecha retrocedió: {diario['fecha'].max().date()} < {anterior['fecha'].max().date()}")
    hasta = min(diario["fecha"].max(), anterior["fecha"].max())
    nuevo = diario.loc[diario["fecha"] <= hasta, "indice"].sum()
    viejo = anterior.loc[anterior["fecha"] <= hasta, "indice"].sum()
    if viejo > 0 and abs(nuevo - viejo) / viejo > MAX_CAMBIO_HISTORICO:
        problemas.append(f"el total histórico cambió {100 * (nuevo - viejo) / viejo:+.1f} % (máximo {100 * MAX_CAMBIO_HISTORICO:.0f} %)")
    return problemas


# publicación
def actual() -> dict:
    """versión vigente de cada región, ej {"uy": {"version": "2026-12-04T171300", "publicada": "..."}}"""
    ruta = dir_releases() / "actual.json"
    return json.loads(ruta.read_text()) if ruta.exists() else {}


def armar_meta(r: Region, version: str, diario: pd.DataFrame, cal: dict) -> dict:
    det = pd.read_parquet(dir_work(r) / "detecciones.parquet", columns=["fecha", "satelite", "estado"])
    sensores = {sat: {"desde": str(d["fecha"].min()), "hasta": str(d["fecha"].max()), "detecciones_validas": int((d["estado"] == "ok").sum())}
                for sat, d in det.groupby("satelite")}
    # desde qué día los datos son preliminares (NRT): FIRMS los reprocesa después y pueden cambiar un poco
    sats = cal["parametros"]["referencia"] + cal["parametros"].get("respaldo", {}).get("satelites", [])
    definitivos = [cubierto_hasta(r, FUENTE_DE_SATELITE[s], origenes=("archivo", "api_sp")) for s in sats]
    hasta_definitivo = max((d for d in definitivos if d), default=None)
    hasta = diario["fecha"].max().date()
    preliminar = str(hasta_definitivo + timedelta(days=1)) if hasta_definitivo and hasta_definitivo < hasta else None
    return {
        "version": version, "region": r.clave, "nombre": r.nombre, "bbox": r.bbox,
        "preliminar_desde": preliminar,
        "generado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "desde": str(diario["fecha"].min().date()), "hasta": str(diario["fecha"].max().date()),
        "satelites": sensores,
        "calibracion": {"version": cal["version"], "factor_nacional": cal["factor_nacional"]},
        "fuente": "NASA FIRMS (MODIS C6.1, VIIRS S-NPP 375 m)",
    }


def nombre_version(raiz) -> str:
    """fecha y hora UTC. si ya existe (dos corridas en el mismo segundo) se le agrega un número"""
    base = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H%M%S")
    version, n = base, 1
    while (raiz / version).exists() or (raiz / f"_nueva_{version}").exists() or (raiz / "_fallidas" / version).exists():
        n += 1
        version = f"{base}-{n}"
    return version


def correr(r: Region) -> dict:
    raiz = dir_releases()
    raiz.mkdir(parents=True, exist_ok=True)
    version = nombre_version(raiz)
    tmp = raiz / f"_nueva_{version}"
    destino = tmp / r.clave
    destino.mkdir(parents=True)
    try:
        return _publicar(r, raiz, version, tmp, destino)
    except Exception:
        # si algo explota a la mitad, la carpeta también va a _fallidas para poder revisarla
        if tmp.exists():
            (raiz / "_fallidas").mkdir(exist_ok=True)
            tmp.rename(raiz / "_fallidas" / version)
        raise


def _publicar(r: Region, raiz, version, tmp, destino) -> dict:

    for archivo in ARCHIVOS:
        shutil.copy2(dir_work(r) / archivo, destino / archivo)
    diario = pd.read_parquet(destino / "armonizado_diario.parquet")
    version_cal = diario["version_calibracion"].iloc[0]
    shutil.copy2(dir_calibracion(r) / f"{version_cal}.json", destino / "calibracion.json")
    cal = json.loads((destino / "calibracion.json").read_text(encoding="utf-8"))

    vigentes = actual()
    anterior = None
    if r.clave in vigentes:
        anterior = pd.read_parquet(raiz / vigentes[r.clave]["version"] / r.clave / "armonizado_diario.parquet", columns=["fecha", "indice"])

    problemas = (control_fechas_completas(diario) + control_valores(diario)
                 + control_zonas(diario, json.loads((destino / "zonas.geojson").read_text(encoding="utf-8")))
                 + control_mensual(diario, pd.read_parquet(destino / "armonizado_mensual.parquet"))
                 + control_contra_anterior(diario, anterior))
    if version_cal != r.calibracion_vigente:
        problemas.append(f"se armonizó con {version_cal} pero la vigente es {r.calibracion_vigente}: volver a correr armonizar")

    meta = armar_meta(r, version, diario, cal)
    (destino / "meta.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")

    registro = {"version": version, "region": r.clave, "fecha": meta["generado"], "hasta": meta["hasta"],
                "calibracion": version_cal, "filas": len(diario), "problemas": problemas}
    if problemas:
        (raiz / "_fallidas").mkdir(exist_ok=True)
        tmp.rename(raiz / "_fallidas" / version)
        registro["publicada"] = False
    else:
        tmp.rename(raiz / version)
        # solo se cambia la entrada de esta región. se escribe a un archivo aparte y se renombra,
        # así actual.json nunca queda escrito a medias
        vigentes[r.clave] = {"version": version, "publicada": meta["generado"], "hasta": meta["hasta"]}
        nuevo = raiz / "actual.json.tmp"
        nuevo.write_text(json.dumps(vigentes, indent=1))
        nuevo.replace(raiz / "actual.json")
        registro["publicada"] = True

    with open(raiz / "corridas.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(registro, ensure_ascii=False) + "\n")
    return registro

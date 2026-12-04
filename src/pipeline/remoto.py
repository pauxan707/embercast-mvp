"""sincroniza data/ con el bucket de R2 (Cloudflare), que es donde quedan los datos cuando el pipeline
corre en GitHub Actions (ahí no hay disco que dure de una corrida a la otra)

- al empezar la corrida se baja raw/<region>/ (para no volver a descargar todo de FIRMS), actual.json,
  corridas.jsonl y la versión vigente (para poder compararla con la nueva)
- al terminar se sube raw/, la versión nueva, corridas.jsonl y recién al final actual.json.
  la api solo mira actual.json, así que nunca ve una versión subida a medias

R2 se usa con la misma API que S3 de Amazon (por eso boto3). si no están las variables R2_*, no hace nada
y todo queda en el disco local"""
import json
import os
from pathlib import Path

from . import config

VARIABLES = ("R2_ENDPOINT", "R2_BUCKET", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY")
VERSIONES_A_GUARDAR = 14  # versiones viejas que se dejan en el bucket, por si hay que volver atrás


def configurado() -> bool:
    if not all(os.getenv(v) for v in VARIABLES):
        return False
    # error común: poner el nombre del bucket en R2_ENDPOINT. mejor cortar acá con un mensaje claro
    if not os.environ["R2_ENDPOINT"].startswith(("https://", "http://")):
        raise SystemExit("R2_ENDPOINT tiene que ser la url de la cuenta de R2: https://<ACCOUNT_ID>.r2.cloudflarestorage.com "
                         f"(ahora vale {os.environ['R2_ENDPOINT']!r})")
    return True


def _cliente():
    import boto3
    return boto3.client("s3", endpoint_url=os.environ["R2_ENDPOINT"], region_name="auto",
                        aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],
                        aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"])


def _claves(s3, prefijo: str) -> list[str]:
    claves = []
    for pagina in s3.get_paginator("list_objects_v2").paginate(Bucket=os.environ["R2_BUCKET"], Prefix=prefijo):
        claves += [o["Key"] for o in pagina.get("Contents", [])]
    return claves


def _bajar_prefijo(s3, prefijo: str) -> int:
    claves = _claves(s3, prefijo)
    for clave in claves:
        destino = config.DATA_DIR / clave
        destino.parent.mkdir(parents=True, exist_ok=True)
        s3.download_file(os.environ["R2_BUCKET"], clave, str(destino))
    return len(claves)


def _subir(s3, ruta: Path):
    s3.upload_file(str(ruta), os.environ["R2_BUCKET"], ruta.relative_to(config.DATA_DIR).as_posix())


def bajar(r: config.Region) -> dict:
    if not configurado():
        return {"r2": "no configurado, se usa el disco local"}
    s3 = _cliente()
    resumen = {"raw": _bajar_prefijo(s3, f"raw/{r.clave}/")}
    for nombre in ("actual.json", "corridas.jsonl"):
        resumen[nombre] = _bajar_prefijo(s3, f"releases/{nombre}")
    actual = config.dir_releases() / "actual.json"
    if actual.exists():
        vigentes = json.loads(actual.read_text())
        if r.clave in vigentes:
            resumen["version_vigente"] = _bajar_prefijo(s3, f"releases/{vigentes[r.clave]['version']}/{r.clave}/")
    return resumen


def subir(r: config.Region, publicacion: dict, inicio: float) -> dict:
    """publicacion es lo que devuelve publicar.correr. inicio es la hora (time.time()) en que empezó la corrida:
    de raw/ se sube solo lo que cambió desde entonces"""
    if not configurado():
        return {"r2": "no configurado, se usa el disco local"}
    s3 = _cliente()
    raiz_raw = config.dir_raw(r)
    locales = {p.relative_to(config.DATA_DIR).as_posix() for p in raiz_raw.rglob("*") if p.is_file()}
    subidos = 0
    for p in raiz_raw.rglob("*"):
        if p.is_file() and p.stat().st_mtime >= inicio:
            _subir(s3, p)
            subidos += 1
    # los tramos de la API que la descarga borró (porque cambiaron) también se borran del bucket
    sobran = [c for c in _claves(s3, f"raw/{r.clave}/") if c not in locales]
    for clave in sobran:
        s3.delete_object(Bucket=os.environ["R2_BUCKET"], Key=clave)

    raiz = config.dir_releases()
    carpeta = raiz / publicacion["version"] if publicacion["publicada"] else raiz / "_fallidas" / publicacion["version"]
    for p in sorted(carpeta.rglob("*")):
        if p.is_file():
            _subir(s3, p)
    _subir(s3, raiz / "corridas.jsonl")
    if publicacion["publicada"]:
        _subir(s3, raiz / "actual.json")  # siempre último
        borradas = limpiar_versiones_viejas(s3, r)
    else:
        borradas = []
    return {"raw_subidos": subidos, "raw_borrados": len(sobran), "version": carpeta.name,
            "publicada": publicacion["publicada"], "versiones_borradas": borradas}


def limpiar_versiones_viejas(s3, r: config.Region) -> list[str]:
    """deja las últimas VERSIONES_A_GUARDAR versiones de la región y borra las anteriores"""
    vigente = json.loads((config.dir_releases() / "actual.json").read_text())[r.clave]["version"]
    claves = [c for c in _claves(s3, "releases/") if c.count("/") >= 3 and c.split("/")[2] == r.clave and not c.startswith("releases/_")]
    versiones = sorted({c.split("/")[1] for c in claves})
    viejas = [v for v in versiones[:-VERSIONES_A_GUARDAR] if v != vigente]
    for clave in claves:
        if clave.split("/")[1] in viejas:
            s3.delete_object(Bucket=os.environ["R2_BUCKET"], Key=clave)
    return viejas

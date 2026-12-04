"""trae la versión vigente desde el bucket de R2 al disco local de la api.

en Cloud Run el disco es temporal: al arrancar está vacío. por eso, si están las variables R2_*, la api baja
releases/actual.json y la carpeta de la versión vigente de cada región. después vuelve a mirar actual.json
cada CADA_SEGUNDOS como mucho, y si cambió baja la versión nueva.

se hace adentro de un pedido (y no en un hilo aparte) porque Cloud Run casi no da CPU entre pedidos.
si R2 falla, se sigue sirviendo lo que ya está en el disco"""
import json
import logging
import os
import shutil
import threading
import time
from pathlib import Path

VARIABLES = ("R2_ENDPOINT", "R2_BUCKET", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY")
CADA_SEGUNDOS = 600

_lock = threading.Lock()
_ultima = {"vez": 0.0}
log = logging.getLogger("embercast.sincronizar")


def configurado() -> bool:
    return all(os.getenv(v) for v in VARIABLES)


def _cliente():
    import boto3
    return boto3.client("s3", endpoint_url=os.environ["R2_ENDPOINT"], region_name="auto",
                        aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],
                        aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"])


def sincronizar(dir_releases: Path) -> bool:
    """baja lo que falte. devuelve True si cambió algo"""
    s3 = _cliente()
    bucket = os.environ["R2_BUCKET"]
    remoto = json.loads(s3.get_object(Bucket=bucket, Key="releases/actual.json")["Body"].read())
    ruta_local = dir_releases / "actual.json"
    local = json.loads(ruta_local.read_text()) if ruta_local.exists() else {}
    if remoto == local:
        return False

    for region, info in remoto.items():
        carpeta = dir_releases / info["version"] / region
        if carpeta.exists():
            continue
        tmp = dir_releases / f"_bajando_{info['version']}_{region}"
        shutil.rmtree(tmp, ignore_errors=True)
        prefijo = f"releases/{info['version']}/{region}/"
        for pagina in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefijo):
            for o in pagina.get("Contents", []):
                destino = tmp / o["Key"][len(prefijo):]
                destino.parent.mkdir(parents=True, exist_ok=True)
                s3.download_file(bucket, o["Key"], str(destino))
        carpeta.parent.mkdir(parents=True, exist_ok=True)
        tmp.rename(carpeta)  # la carpeta aparece completa o no aparece

    nuevo = dir_releases / "actual.json.tmp"
    nuevo.write_text(json.dumps(remoto))
    nuevo.replace(ruta_local)

    # las versiones que ya no se usan se borran, porque en Cloud Run el disco es memoria
    en_uso = {info["version"] for info in remoto.values()}
    for carpeta in dir_releases.iterdir():
        if carpeta.is_dir() and carpeta.name not in en_uso:
            shutil.rmtree(carpeta, ignore_errors=True)
    return True


def quizas_sincronizar(dir_releases: Path):
    """sincroniza si pasó CADA_SEGUNDOS desde la última vez. si otro pedido ya está sincronizando, no espera"""
    if not configurado() or time.time() - _ultima["vez"] < CADA_SEGUNDOS:
        return
    primera_vez = not (dir_releases / "actual.json").exists()
    # la primera vez sí se espera (si no, no hay nada para responder); después, el que llega primero sincroniza
    if not _lock.acquire(blocking=primera_vez):
        return
    try:
        if time.time() - _ultima["vez"] < CADA_SEGUNDOS:
            return
        dir_releases.mkdir(parents=True, exist_ok=True)
        if sincronizar(dir_releases):
            log.info("versión nueva bajada de R2")
    except Exception:  # noqa: BLE001  si R2 falla se sigue con lo que hay
        log.exception("no se pudo sincronizar con R2")
    finally:
        _ultima["vez"] = time.time()
        _lock.release()

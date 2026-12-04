"""tests de la sincronización con R2, contra un S3 falso local (moto), sin conectarse a Cloudflare"""
import json

import boto3
import pytest

from src.api.app import sincronizar
from src.pipeline import config, remoto

moto_server = pytest.importorskip("moto.server")
R = config.REGIONES["uy"]


@pytest.fixture(scope="module")
def servidor():
    s = moto_server.ThreadedMotoServer(port=0, verbose=False)
    s.start()
    host, puerto = s.get_host_and_port()
    yield f"http://{host}:{puerto}"
    s.stop()


@pytest.fixture
def bucket(servidor, monkeypatch, tmp_path):
    nombre = f"prueba-{tmp_path.name.lower().replace('_', '-')}"[:60]
    for var, valor in {"R2_ENDPOINT": servidor, "R2_BUCKET": nombre, "R2_ACCESS_KEY_ID": "x", "R2_SECRET_ACCESS_KEY": "x"}.items():
        monkeypatch.setenv(var, valor)
    boto3.client("s3", endpoint_url=servidor, region_name="us-east-1", aws_access_key_id="x",
                 aws_secret_access_key="x").create_bucket(Bucket=nombre)
    return nombre


def armar_corrida(data_dir, version):
    """lo que deja una corrida del pipeline en el disco: raw/, una versión y actual.json"""
    (data_dir / "raw" / "uy" / "firms").mkdir(parents=True, exist_ok=True)
    (data_dir / "raw" / "uy" / "firms" / "modis_2025.csv").write_text("latitude\n")
    carpeta = data_dir / "releases" / version / "uy"
    carpeta.mkdir(parents=True)
    (carpeta / "meta.json").write_text(json.dumps({"version": version}))
    vigentes_ruta = data_dir / "releases" / "actual.json"
    vigentes = json.loads(vigentes_ruta.read_text()) if vigentes_ruta.exists() else {}
    vigentes["uy"] = {"version": version}
    vigentes_ruta.write_text(json.dumps(vigentes))
    with open(data_dir / "releases" / "corridas.jsonl", "a") as f:
        f.write(json.dumps({"version": version}) + "\n")


def test_pipeline_sube_y_la_api_baja(bucket, tmp_path, monkeypatch):
    pipeline_dir, api_dir = tmp_path / "pipeline", tmp_path / "api"
    monkeypatch.setattr(config, "DATA_DIR", pipeline_dir)
    armar_corrida(pipeline_dir, "v1")
    remoto.subir(R, {"version": "v1", "publicada": True}, inicio=0)

    assert sincronizar.sincronizar(api_dir / "releases") is True
    assert json.loads((api_dir / "releases" / "actual.json").read_text())["uy"]["version"] == "v1"
    assert (api_dir / "releases" / "v1" / "uy" / "meta.json").exists()
    assert sincronizar.sincronizar(api_dir / "releases") is False  # no cambió nada

    # sale una versión nueva: la api la baja y borra la vieja de su disco
    armar_corrida(pipeline_dir, "v2")
    remoto.subir(R, {"version": "v2", "publicada": True}, inicio=0)
    assert sincronizar.sincronizar(api_dir / "releases") is True
    assert (api_dir / "releases" / "v2" / "uy" / "meta.json").exists()
    assert not (api_dir / "releases" / "v1").exists()


def test_la_corrida_siguiente_recupera_lo_guardado(bucket, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "corrida1")
    armar_corrida(tmp_path / "corrida1", "v1")
    remoto.subir(R, {"version": "v1", "publicada": True}, inicio=0)

    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "corrida2")
    remoto.bajar(R)
    assert (tmp_path / "corrida2" / "raw" / "uy" / "firms" / "modis_2025.csv").exists()
    assert (tmp_path / "corrida2" / "releases" / "v1" / "uy" / "meta.json").exists()


def test_version_fallida_no_cambia_actual(bucket, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    armar_corrida(tmp_path, "v1")
    remoto.subir(R, {"version": "v1", "publicada": True}, inicio=0)
    (tmp_path / "releases" / "_fallidas" / "v2" / "uy").mkdir(parents=True)
    (tmp_path / "releases" / "_fallidas" / "v2" / "uy" / "meta.json").write_text("{}")
    remoto.subir(R, {"version": "v2", "publicada": False}, inicio=0)
    s3 = remoto._cliente()
    actual = json.loads(s3.get_object(Bucket=bucket, Key="releases/actual.json")["Body"].read())
    assert actual["uy"]["version"] == "v1"
    assert "releases/_fallidas/v2/uy/meta.json" in remoto._claves(s3, "releases/_fallidas/")


def test_se_borran_las_versiones_viejas(bucket, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(remoto, "VERSIONES_A_GUARDAR", 2)
    for v in ["v1", "v2", "v3", "v4"]:
        armar_corrida(tmp_path, v)
        remoto.subir(R, {"version": v, "publicada": True}, inicio=0)
    versiones = {c.split("/")[1] for c in remoto._claves(remoto._cliente(), "releases/") if c.count("/") >= 3}
    assert versiones == {"v3", "v4"}


def test_tramos_borrados_localmente_se_borran_del_bucket(bucket, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    armar_corrida(tmp_path, "v1")
    viejo = tmp_path / "raw" / "uy" / "firms_api" / "viirs-snpp" / "NRT_2026-01-01_2026-01-05.csv"
    viejo.parent.mkdir(parents=True)
    viejo.write_text("latitude\n")
    remoto.subir(R, {"version": "v1", "publicada": True}, inicio=0)
    viejo.unlink()
    remoto.subir(R, {"version": "v1", "publicada": True}, inicio=0)
    assert "raw/uy/firms_api/viirs-snpp/NRT_2026-01-01_2026-01-05.csv" not in remoto._claves(remoto._cliente(), "raw/")


def test_endpoint_mal_configurado_da_un_error_claro(monkeypatch):
    for var in remoto.VARIABLES:
        monkeypatch.setenv(var, "x")
    monkeypatch.setenv("R2_ENDPOINT", "embercast-data")  # el nombre del bucket en lugar de la url
    with pytest.raises(SystemExit, match="R2_ENDPOINT"):
        remoto.configurado()

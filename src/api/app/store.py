"""unico modulo que sabe dobde y como se guardan los datos"""
import json
import os #para acceder despues a la variable de data_dir
from datetime import date, timedelta
from functools import lru_cache #cache de las funciones, no volver a cargar datos
from pathlib import Path

DATA_DIR = Path(os.getenv("DATA_DIR", Path(__file__).resolve().parents[3] / "data"))


def listar_regiones():
    """devuelve lista ord alfb con nombres de regiones que hay en la carpeta de datos armonizados"""
    regiones = []

    for archivo in DATA_DIR.glob("*/harmonized.json"):
        nombre = archivo.parent.name
        regiones.append(nombre)

    regiones.sort()

    return regiones

@lru_cache
def cargar(region):
    """devuelve los datos como un diccionario"""
    archivo = DATA_DIR / region / "harmonized.json"

    with open(archivo, "r", encoding="utf-8") as f:
        datos = json.load(f)

    return datos

@lru_cache
def serie_diaria(region, zona_pedida=None):
    """devuelve los datos de la region dia por dia: fecha, cant celdas MODIS y VIIRS, indice armonizado"""
    datos = cargar(region)
    meta = datos["meta"]
    cant_dias = meta["nDays"]
    modis = [0] * cant_dias
    viirs = [0] * cant_dias
    indice = [0.0] * cant_dias
    for zona in datos["depts"]:
        if zona_pedida is not None and zona["id"] != zona_pedida:
            continue
        for i, m, v, t in zona["days"]: #i es el dia, m celdas modis, v celdas viirs, t terra
            modis[i] += m
            viirs[i] += v
            #sai ya hay datos de VIIRS, usamos esos datos
            if i >= meta["viirsStart"]:
                indice[i] += v
            #si todavia no hay VIIRS, usamos MODIS calibrado
            elif i >= meta["aquaStart"]:
                indice[i] += zona["k"] * m
            #en los dias anteriores usamos solamente Terra
            else:
                indice[i] += zona["kT"] * t
    inicio = date.fromisoformat(meta["start"])
    resultados = []

    for i in range(cant_dias):
        fecha = inicio + timedelta(days=i)

        resultados.append(
            (fecha, modis[i], viirs[i], indice[i])
        )

    return resultados

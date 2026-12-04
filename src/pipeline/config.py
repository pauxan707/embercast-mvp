"""configuración del pipeline: regiones y carpetas.
para agregar una región nueva alcanza con sumarla a REGIONES"""
import os
from dataclasses import dataclass, field
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.getenv("DATA_DIR", RAIZ / "data"))

# tamaño de las celdas en grados. la grilla es la misma para todas las regiones
CELDA_FINA = 0.01    # ~1 km, la que usamos para contar celdas activas
CELDA_GRUESA = 0.25  # ~25 km, para el mapa y el modelo
MARGEN_PAIS = 0.005  # ~500 m. los datos de la API se recortan con el contorno del país más este margen
                     # (con este margen el recorte coincide en un 99,97 % con la asignación por país de FIRMS)


@dataclass(frozen=True)
class Fuente:
    """un producto de FIRMS"""
    nombre: str        # como aparece en la url del archivo anual, ej "viirs-snpp"
    sensor: str        # MODIS o VIIRS
    desde: int         # primer año con datos
    api: str           # nombre en la API de FIRMS, sin el _SP / _NRT del final


FUENTES = (
    Fuente("modis", "MODIS", 2000, "MODIS"),
    Fuente("viirs-snpp", "VIIRS", 2012, "VIIRS_SNPP"),
    Fuente("viirs-jpss1", "VIIRS", 2018, "VIIRS_NOAA20"),  # NOAA-20, por ahora se baja pero no se usa
)


@dataclass(frozen=True)
class Region:
    clave: str
    nombre: str
    pais_firms: str              # nombre del país en los archivos de FIRMS
    iso3: str                    # código del país para geoBoundaries
    nivel_zonas: str             # ADM1 = departamentos
    bbox: tuple                  # lat_min, lat_max, lon_min, lon_max
    prop_id: str = "shapeISO"      # campos del geojson de zonas (así vienen en geoBoundaries)
    prop_nombre: str = "shapeName"
    tolerancia_zona: float = 0.03  # si una celda cae fuera de los polígonos, se asigna a la zona más cercana si está a menos de esto (grados)
    calibracion_vigente: str = "v1"  # la calibración que usa la corrida diaria
    fuentes: tuple = field(default=FUENTES)


REGIONES = {
    "uy": Region(
        clave="uy",
        nombre="Uruguay",
        pais_firms="Uruguay",
        iso3="URY",
        nivel_zonas="ADM1",
        bbox=(-35.25, -30.0, -58.5, -53.0),
    ),
}


def region(clave: str) -> Region:
    if clave not in REGIONES:
        raise SystemExit(f"Región desconocida: {clave!r}. Opciones: {sorted(REGIONES)}")
    return REGIONES[clave]


# carpetas:
# raw/          lo que se descarga, sin tocar
# work/         resultados intermedios, se pueden borrar y regenerar desde raw/
# calibracion/  factores de calibración (estos sí van al repo)
# releases/     lo que lee la API, una carpeta por versión

def dir_raw(r: Region) -> Path:
    return DATA_DIR / "raw" / r.clave


def dir_work(r: Region) -> Path:
    return DATA_DIR / "work" / r.clave


def dir_calibracion(r: Region) -> Path:
    return DATA_DIR / "calibracion" / r.clave


def dir_releases() -> Path:
    return DATA_DIR / "releases"

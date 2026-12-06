# EmberCast MVP

Registro armonizado de focos de calor MODIS y VIIRS (NASA FIRMS) para Uruguay, servido a través de una API. Proyecto del Reto informático (UCU), Equipo 3.

## Estructura del proyecto

```
embercast-mvp/
├── .github/workflows/
│   ├── pipeline-diario.yml   corre el pipeline todos los días
│   ├── deploy-api.yml        despliega la API en Cloud Run
│   ├── web.yml               publica la web en GitHub Pages
│   └── tests.yml             corre los tests en cada push
├── data/
│   └── calibracion/uy/       calibración del satélite (v1.json, v2.json)
├── src/
│   ├── api/                  API en FastAPI
│   │   ├── app/
│   │   │   ├── main.py         rutas de la API
│   │   │   ├── store.py        lectura de los datos (único módulo que conoce el formato)
│   │   │   └── sincronizar.py  baja de R2 la versión vigente
│   │   ├── Dockerfile
│   │   └── requirements.in / requirements.txt
│   └── pipeline/             descarga, armonización y publicación
│       ├── descarga.py         datos de FIRMS
│       ├── normalizar.py       esquema común y filtros
│       ├── grilla.py           celdas activas de 1 km
│       ├── calibrar.py         calibración entre sensores
│       ├── armonizar.py        índice diario, mensual y climatología
│       ├── publicar.py         controles y publicación de versiones
│       ├── remoto.py           sincronización con R2
│       ├── config.py           configuración
│       └── requirements.in / requirements.txt
├── tests/
│   ├── test_api.py           tests de la API
│   ├── test_harmonization.py tests de la armonización
│   ├── test_descarga.py      tests de la descarga
│   └── test_remoto.py        tests de la sincronización con R2
├── web/                      interfaz en React (Vite)
│   ├── public/               logo, íconos y CNAME
│   └── src/
│       ├── api/              cliente de la API
│       ├── componentes/      gráficos, selector de zona, encabezado, etc.
│       └── paginas/          Home, Calendario, Mapa, Planificador, Recursos, About us
├── requirements-dev.in / requirements-dev.txt
└── CNAME
```

Falta implementar `src/model/` (modelo de riesgo a 7 días con NASA POWER), que quedó fuera del MVP.

## Instalación

Python 3.10 o superior. Todo se corre desde la raíz del repositorio.

Crear y activar el entorno virtual:

```
python -m venv .venv
.venv\Scripts\activate          # Windows
source .venv/bin/activate       # Linux / Mac
```

Instalar las dependencias:

```
pip install -r requirements-dev.txt
```

Los `requirements.txt` tienen las versiones exactas de todas las dependencias (también las de las dependencias), para que la compu de cada uno, GitHub Actions y Cloud Run instalen lo mismo. Se generan a partir de los `requirements.in`, que solo dicen qué paquetes usamos. Para agregar un paquete o actualizar versiones, se edita el `.in` y se regenera con [uv](https://docs.astral.sh/uv/):

```
uv pip compile --python-version 3.12 src/api/requirements.in -o src/api/requirements.txt
uv pip compile --python-version 3.12 src/pipeline/requirements.in -o src/pipeline/requirements.txt
uv pip compile --python-version 3.12 requirements-dev.in -o requirements-dev.txt
```

## Uso

Levantar la API:

```
uvicorn src.api.app.main:app --reload
```

La API queda en http://localhost:8000 y la documentación interactiva en http://localhost:8000/docs.

Correr los tests:

```
python -m pytest
```

## Pipeline de armonización

Cada paso lee lo que dejó el anterior:

```
python -m src.pipeline descargar uy    # FIRMS + límites de zonas -> data/raw/uy/ (con MAP_KEY, también lo posterior al archivo anual)
python -m src.pipeline normalizar uy   # esquema común -> data/work/uy/detecciones.parquet
python -m src.pipeline grilla uy       # celdas activas de 1 km -> data/work/uy/celdas_activas.parquet
```

La descarga usa el archivo anual de FIRMS por país (no necesita clave) y, para lo que todavía no está publicado ahí, la API de FIRMS por área (el rectángulo de la región, recortado después con el contorno del país, porque la API por país de FIRMS está deshabilitada). Para la API hay que definir la variable de entorno `MAP_KEY` (se pide gratis en https://firms.modaps.eosdis.nasa.gov/api/map_key/). Si para un mismo día hay datos de más de un origen, vale el archivo anual, después el procesamiento estándar (SP) y por último el casi tiempo real (NRT). Los días NRT son preliminares y la API lo indica en `/meta` (`preliminary_from`).

La calibración entre sensores no se corre todos los días: se ajusta a mano, una vez por versión, y queda en el repositorio (`data/calibracion/uy/v1.json`). La corrida diaria aplica la versión indicada en `calibracion_vigente` (`src/pipeline/config.py`).

```
python -m src.pipeline calibrar uy v1  # ajusta la versión v1 (las versiones se definen en src/pipeline/calibrar.py)
```

Después se calcula el índice y se publica una versión nueva para la API:

```
python -m src.pipeline armonizar uy    # índice diario, mensual y climatología -> data/work/uy/
python -m src.pipeline publicar uy     # controles y publicación -> data/releases/<versión>/uy/ y data/releases/actual.json
python -m src.pipeline diario uy       # todo lo anterior menos calibrar (lo que corre el servidor una vez por día)
```

Si algún control falla, la versión queda en `data/releases/_fallidas/` y la API sigue con la anterior. Cada corrida queda anotada en `data/releases/corridas.jsonl`.

## Rutas

Todas van bajo el prefijo `/v1` y devuelven JSON. La API solo lee la versión publicada por el pipeline (`data/releases/actual.json`) y la consulta con DuckDB; cuando se publica una versión nueva la toma sola, sin reiniciar.

| Ruta | Qué devuelve |
| --- | --- |
| `GET /health` | Estado del servicio y versión vigente de cada región |
| `GET /regions` | Regiones con nombre, límites y zonas |
| `GET /regions/{region}/meta` | Rango de fechas de cada satélite y versión de la calibración |
| `GET /regions/{region}/zones` | Límites de las zonas en GeoJSON |
| `GET /regions/{region}/activity` | Índice armonizado (con banda de incertidumbre) y conteos MODIS/VIIRS por día, mes o año (`from`, `to`, `agg`, `zone`) |
| `GET /regions/{region}/climatology` | Mediana y percentiles del índice para cada mes del año (`zone`) |
| `GET /regions/{region}/cells` | Celdas activas de 1 km en GeoJSON (`date` o `from`/`to` de hasta 31 días, `bbox` opcional) |
| `GET /regions/{region}/detections` | Detecciones originales de FIRMS de un día, también las descartadas (`date`, `sensor`) |
| `GET /regions/{region}/calibration` | Factores de calibración y resultados de las validaciones |
| `GET /runs/latest` | Última corrida del pipeline |

Ejemplo: `GET /v1/regions/uy/activity?from=2023-01-01&to=2023-12-31&agg=month`

Cada respuesta trae un bloque `meta` con la versión de los datos y el tipo de dato (`observed` para detecciones de FIRMS, `derived` para el índice armonizado). Las respuestas de `/regions/...` llevan un `ETag` con la versión vigente.

## Despliegue

Todo corre sin servidor propio:

- **Pipeline:** GitHub Actions (`.github/workflows/pipeline-diario.yml`) corre `python -m src.pipeline diario uy` todos los días a las 07:17 de Uruguay, o a mano con *Run workflow*. Al empezar baja de R2 lo que ya había y al terminar sube la versión nueva.
- **Datos:** un bucket de Cloudflare R2 con la misma estructura que `data/` (`raw/`, `releases/`).
- **API:** Cloud Run (`.github/workflows/deploy-api.yml`), que se despliega cuando cambia `src/api/` en `main`. Al arrancar baja de R2 la versión vigente y cada 10 minutos se fija si hay una nueva.

Secrets del repositorio: `MAP_KEY`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` (lectura y escritura, para el pipeline), `R2_READ_ACCESS_KEY_ID`, `R2_READ_SECRET_ACCESS_KEY` (solo lectura, para la API) y `GCP_SA_KEY`. Variables: `R2_ENDPOINT`, `R2_BUCKET`, `GCP_PROJECT`, `GCP_REGION`.

La primera vez, correr primero el pipeline y después desplegar la API (si no, la API arranca sin datos).

## Datos

Los datos los genera el pipeline (ver arriba) y no van al repositorio, salvo la calibración (`data/calibracion/`). Si están en otra carpeta, se puede indicar con la variable de entorno `DATA_DIR`.

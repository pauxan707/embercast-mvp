# EmberCast MVP

Registro armonizado de focos de calor MODIS y VIIRS (NASA FIRMS) para Uruguay y California, servido a través de una API. Proyecto del Reto informático (UCU), Equipo 3.

## Estructura del proyecto

```
embercast-mvp/
├── data/                   datos armonizados, uno por región
│   ├── uy/harmonized.json
│   └── ca/harmonized.json
├── src/
│   └── api/                API en FastAPI
│       ├── app/
│       │   ├── main.py     rutas de la API
│       │   └── store.py    lectura de los datos (único módulo que conoce el formato)
│       └── requirements.txt
└── tests/
    ├── test_api.py         tests de la API
    ├── test_harmonization.py
    └── test_modelo.py
```

Falta implementra: `src/pipeline/` (descarga de FIRMS y armonización), `src/model/` (modelo de riesgo a 7 días con NASA POWER) y `web/` (interfaz en React).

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
pip install -r src/api/requirements.txt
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

## Rutas

Todas van bajo el prefijo `/v1` y devuelven JSON.

| Ruta | Qué devuelve |
| --- | --- |
| `GET /health` | Estado del servicio y última fecha de datos de cada región |
| `GET /regions` | Regiones con nombre, límites y zonas |
| `GET /regions/{region}/meta` | Rango de fechas de cada sensor |
| `GET /regions/{region}/activity` | Índice armonizado y conteos MODIS/VIIRS por día, mes o año (`from`, `to`, `agg`, `zone`) |
| `GET /regions/{region}/calibration` | Factores de calibración y resultados de la validación |

Ejemplo: `GET /v1/regions/uy/activity?from=2023-01-01&to=2023-12-31&agg=month`

## Datos

`data/<region>/harmonized.json` es una copia de la salida de `pipeline/03_harmonize.py` del repositorio de Space Apps (https://github.com/pauxan707/EmberCast-NASA-Space-Apps), con datos NASA FIRMS hasta el 31/12/2025. Si los datos están en otra carpeta, se puede indicar con la variable de entorno `DATA_DIR`.

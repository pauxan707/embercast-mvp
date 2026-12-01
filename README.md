# EmberCast MVP

## API

Python 3.10+
    cd api
    python -m venv .venv
    source .venv/bin/activate        # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    uvicorn app.main:app --reload

## Datos

`data/<region>/harmonized.json` es una copia de la salida de `pipeline/03_harmonize.py`
del repo (https://github.com/pauxan707/EmberCast-NASA-Space-Apps),
con datos NASA FIRMS hasta 2025-12-31
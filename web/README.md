# EmberCast · web

Interfaz en React (Vite). Todos los datos los pide a la API de EmberCast (`src/api/`), no hay archivos de datos en la web.

## Correr en una compu

Necesita Node 22 y la API corriendo (ver el README de la raíz).

```
cd web
npm install
cp .env.example .env        # y poner VITE_API_URL=http://localhost:8000
npm run dev                 # http://localhost:5173
```

`npm run lint` revisa el código y `npm run build` arma la versión publicable en `dist/`.

## Páginas

| Ruta | Qué muestra | Rutas de la API |
| --- | --- | --- |
| `#/calendario` | Calendario de quemas (meses × años), comparación con lo normal, gráfico anual armonizado vs. sin armonizar, CSV | `/activity`, `/climatology`, `/meta` |
| `#/mapa` | Departamentos según la actividad del mes frente a lo normal y focos de la última semana | `/zones`, `/zones/summary`, `/cells`, `/meta` |
| `#/planificador` | Lo típico de un departamento en un mes y los departamentos más tranquilos ese mes | `/climatology`, `/zones/climatology` |

Las llamadas a la API están todas en `src/api/rutas.js`.

## Publicación

`.github/workflows/web.yml` la construye y la publica en GitHub Pages cuando cambia `web/` en `main`. La URL de la API sale de la variable del repositorio `API_URL`.

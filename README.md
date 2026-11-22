# Tablero de mando climatológico (Dash)

Dashboard en **Dash puro** para el monitoreo climatológico de una red de estaciones,
con mapa interactivo y un apartado de **control de calidad del aire** (ICA, contaminantes
vs. guía OMS, estado de la red y mapa de calor de PM2.5).

## Páginas

| Ruta     | Página | Contenido |
|----------|--------|-----------|
| `/`      | Inicio | Bienvenida, cinco métricas de la red, resumen de clima y aire (serie de 48 h) y alertas activas |
| `/clima` | Clima  | Mapa de estaciones, estadísticos de 24 h por variable (actual, Δ 1 h, mín., máx., media, mediana, desv. est., tendencia 6 h), series de 48 h contra el promedio de la red y tabla comparativa |
| `/aire`  | Aire   | Mapa del ICA, estadísticos de 24 h por contaminante contra la guía OMS (% de la guía, P95, horas sobre guía), series de 48 h, tabla de red y mapa de calor de PM2.5 |

Un clic en el mapa o en una fila de la tabla selecciona la estación. La selección se mantiene al cambiar de página.
El botón de la barra superior alterna entre modo claro y oscuro (se guarda en el navegador).

## Estructura

```
├── assets/css/        # base.css (tokens y tipografía), components.css (paneles, tablas), layout.css (grilla sin scroll)
├── main.py            # crea la app Dash (use_pages=True)
├── pages/             # home.py, clima.py, aire.py
├── src/
│   ├── aqi.py         # ICA (EPA) y valores guía OMS
│   ├── stats.py       # medidas de resumen y punto de rocío
│   ├── components.py  # tablas y figuras (tema claro y oscuro)
│   ├── data.py        # datos simulados compartidos
│   └── layout.py      # barra superior, tema y selección de estación
├── pyproject.toml
└── uv.lock
```

## Ejecutar

```bash
uv sync
uv run main.py
```

Abre http://localhost:8050

Sin uv: `pip install dash plotly pandas numpy && python main.py`

## Datos reales

Los datos se simulan en `src/data.py` → `load_data()`. Reemplaza esa función por una
lectura de tu API/BD que devuelva un DataFrame con las columnas:

`timestamp, estacion, lat, lon, temp, humedad, viento, precip, presion, pm25, pm10, o3, no2, so2, co`
(el punto de rocío y el `aqi` se calculan en `load_data()`)


## Producción

```bash
uv add gunicorn
uv run gunicorn main:server -b 0.0.0.0:8050
```

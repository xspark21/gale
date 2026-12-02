## Use

```bash
git switch branch_augusto
git pull
uv run src/models/simulacion.py
uv run main.py
```

# branch_augusto cambios

añadi los datos simulados del alonso al proyecto, solo lo coloqué en `src/models/simulacion.py` y eso generó sus archivos pertinentes y luego ajusté esos datos al `src/data.py` para poder usarlos. hice modificaciones en `pages/aire.py`, `pages/clima.py` para que se actualicen a los cambios de region por lo que ahora podemos visualizar a traves de los datos simulados todas las regiones que son los datos base + ruido para que tengan variabilidad. no hace falta usar el script de las comunas pq está subido el csv con los datos ya guardados

## mejoras minimas

ahora al hacer click en una comuna se selecciona y al hacer doble click se hace zoom. estoy aun pensando en si hacerlo por comuna o provincias como marga marga etc

## pendiente

- que el mapa tenga zonas de calor en base a la calidad del aire
- que se pueda expandir tanto el mapa a pantalla completa (del dash) para visualizarlo mejor (si se pueden ver las otras metricas como hover mejor)
- lo mismo para las tablas, graficos etc pero sin hovers
- [x] corregir el estilo del boton de seleccionar region
- cambiar la paleta de colores

### este es el resumen q dio la IA para q sea mas explicito (para otra IA)

```markdown
## Cambios recientes (Branch Augusto)

- **Integración del modelo de simulación (`src/models/simulacion.py`):** Se incorporó el script de simulación física (modelo de caja con advección-difusión y *Gradient Boosting*) para generar las series base (`data/datos_simulados.csv`), métricas e importancia de variables.
- **Adaptación de datos por región (`src/data.py`):** Se conectaron los datos simulados al tablero mediante el catálogo de coordenadas (`data/comunas_chile.csv`), aplicando variabilidad local y ajustes térmicos por latitud para visualizar todas las regiones de Chile bajo demanda sin sobrecargar la memoria.
- **Navegación global por región (`src/layout.py`, `pages/home.py`, `pages/aire.py`, `pages/clima.py`):** Se agregó un selector global de región en la barra superior que actualiza dinámicamente los indicadores, gráficos, tablas y mapas en todas las vistas.

### Mejoras de interacción
- **Control de cámara en el mapa (`src/components.py`):** 1 clic selecciona la comuna manteniendo el encuadre y zoom actual del usuario; 2 clics (o el cambio de región) centra suavemente la cámara en la comuna seleccionada. *(Nota: por evaluar si mantener la granularidad a nivel comunal o agrupar por provincias como Marga Marga, Valparaíso, etc.).*

### Pendiente (Próximos pasos)
- [ ] Agregar capas/zonas de calor (*heatmap* o polígonos coropléticos) en el mapa según el ICA / calidad del aire.
- [ ] Habilitar expansión a pantalla completa (*fullscreen* / modal) para el mapa (conservando los *tooltips* con el resto de métricas al pasar el cursor).
- [ ] Habilitar expansión a pantalla completa para tablas y gráficos (sin *hover* intrusivo).
- [ ] Ajustar los estilos CSS del selector de región (`#region-select`) para integrarlo con los temas claro y oscuro.
- [ ] Actualizar la paleta de colores general del tablero.
```

## structure

```
.
├── assets
│   ├── css
│   └── figs
├── data
│   ├── comunas
│   ├── comunas_chile.csv
│   ├── datos_simulados.csv
│   └── importancia_variables.csv
├── main.py
├── metricas.json
├── pages
│   ├── aire.py
│   ├── clima.py
│   ├── home.py
│   └── __pycache__
├── __pycache__
│   └── main.cpython-313.pyc
├── pyproject.toml
├── README.md
├── src
│   ├── aqi.py
│   ├── components.py
│   ├── data.py
│   ├── layout.py
│   ├── models
│   ├── __pycache__
│   ├── scripts
│   └── stats.py
└── uv.lock
```

# Referencias

- División comunal: polígonos de las comunas de Chile, https://www.bcn.cl/siit/mapas_vectoriales


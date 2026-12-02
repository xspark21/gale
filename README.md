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

- [x] que el mapa tenga zonas de calor en base a la calidad del aire (por mejorar precision)
- [x] que se pueda expandir tanto el mapa a pantalla completa (del dash) para visualizarlo mejor (si se pueden ver las otras metricas como hover mejor [aun no se pueden ver las metricas como hovers o tooltips como se llamen]) 
- [x] lo mismo para las tablas, graficos etc pero sin hovers
- [x] corregir el estilo del boton de seleccionar region
- cambiar la paleta de colores

### este es el resumen q dio la IA para q sea mas explicito (para otra IA)

```markdown
## Contexto del Proyecto (Branch Augusto - Dashboard Ambiental Chile)

### Arquitectura y avances implementados
- **Simulación (`src/models/simulacion.py`):** Modelo físico de caja (advección-difusión) + *Gradient Boosting* que genera `data/datos_simulados.csv`, métricas e importancia de variables.
- **Capa de datos (`src/data.py`):** Cruce de datos simulados con el catálogo `data/comunas_chile.csv`, aplicando variabilidad local y gradiente térmico por latitud para renderizar cualquier región de Chile bajo demanda.
- **Navegación y UI (`src/layout.py`, `pages/home.py`, `pages/aire.py`, `pages/clima.py`):** 
  - Selector global de región en el navbar (con estilos corregidos) que actualiza KPIs, gráficos, tablas y mapas.
  - Modal/expansión a pantalla completa habilitada para mapas, gráficos y tablas.
- **Interacción en mapa (`src/components.py`):** 1 clic selecciona la comuna conservando el zoom/encuadre; 2 clics (o cambio de región) centra la cámara en la comuna. *(En evaluación: mantener nivel comunal vs. agrupar por provincias, ej. Valparaíso, Marga Marga).*

### Tareas pendientes (Foco técnico para el siguiente paso)
1. **Mejorar precisión del mapa de calor (ICA):** Refinar la capa actual en Plotly (`Densitymapbox` / `Choroplethmapbox`) ajustando el `radius`, `opacity` y rangos de color según la norma chilena de calidad del aire (ICA), o evaluar el paso a polígonos GeoJSON si están disponibles.
2. **Tooltips enriquecidos en el mapa:** Configurar `customdata` y `hovertemplate` en la traza del mapa (especialmente útil en vista de pantalla completa) para mostrar métricas adicionales al hacer hover (ej. MP2.5, MP10, temperatura, humedad, viento) sin saturar la interfaz.
3. **Nueva paleta de colores:** Estandarizar una paleta cromática coherente en `src/layout.py` y `src/components.py` (escalas continuas/discretas para ICA y variables climáticas, fondos, tarjetas y acentos).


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


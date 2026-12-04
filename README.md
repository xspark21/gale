## Use

```bash
git clone https://github.com/xspark21/tarea-4.git
git switch branch_augusto
uv run src/models/simulacion.py
uv run main.py
```

# app_ver1
esta branch contiene mis ultimos cambios del _dashboard_ para el modo tecnico

- incorporé version detallado con tarjetas 
- poner mouse encima y apretar shift muestra los detalles. 
- añadi hovers y cards clickeables
- al expandir se muestran detalles en el mapa
- para cerrar la expansion se presiona `Esc`

## pendiente en esta rama

- optimizar la visualizacion del modo nivel pais pq está lento
- arreglar el espaciado de las secciones con detalle pq el texto se sale de la caja
- ajustar que solo se vean estaciones y no todas las comunas con centroides
- ajustar la legenda del ICA y temperatura en pantalla minima hacia otro lado para que se superponga
- incorporar los hovers tooltip del clima al calidad del aire
- añadir utilidades en las demas secciones
- nuevamente insisto en optimizar el renderizado e investigar pq exactamente sucede (supongo q es por las tarjetas y el campo vectorial del viento a nivel pais) 
- corregir el campo vectorial del viento ya que se ve como grilla uniforme
- investigar si se puede usar apis para no calcular datos pesados 

sobre el punto 3 es imperativo hacerlo asi ya que usando esas estaciones fijas vamos a modelar el como se dispersa o se mueve en otras comunas asi apegandonos al estado actual del pais.

> mañana 4 de diciembre me dedicaré a hacer la version con las sugerencias de la clase miercoles 2 de diciembre

## structure

```
.
├── assets
│   ├── css
│   │   ├── base.css
│   │   ├── components.css
│   │   ├── layout.css
│   │   └── tip.css
│   └── js
│       ├── contextual-help.js
│       ├── panel-ux.js
│       └── tips.js
├── data
│   ├── comunas_chile.csv
│   ├── comunas_chile.geojson
│   ├── datos_simulados.csv
│   └── importancia_variables.csv
├── main.py
├── metricas.json
├── pages
│   ├── aire.py
│   ├── clima.py
│   └── home.py
├── pyproject.toml
├── README.md
├── src
│   ├── aqi.py
│   ├── components.py
│   ├── data.py
│   ├── layout.py
│   ├── models
│   │   └── simulacion.py
│   ├── scripts
│   │   ├── comunas.py
│   │   └── exportar_geojson.py
│   ├── stats.py
│   └── tips.py
└── uv.lock
```

# Referencias

- División comunal: polígonos de las comunas de Chile, https://www.bcn.cl/siit/mapas_vectoriales


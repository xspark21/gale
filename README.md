## Use

```bash
git clone https://github.com/xspark21/tarea-4.git
git switch app_ver1
uv run src/models/simulacion.py
uv run main.py
```

# app_ver1 0.2.3
esta branch contiene mis ultimos cambios del _dashboard_ para el modo tecnico

- incorporé version detallado con tarjetas 
- poner mouse encima y apretar shift muestra los detalles. 
- añadi hovers y cards clickeables
- al expandir se muestran detalles en el mapa
- para cerrar la expansion se presiona `Esc`

## pendiente en esta rama

~~optimizar la visualizacion del modo nivel pais pq está lento~~ se descarta uso nacional por el momento
- [x] arreglar el espaciado de las secciones con detalle pq el texto se sale de la caja
- [ ] ajustar que solo se vean estaciones y no todas las comunas con centroides
- [x] ajustar la legenda del ICA y temperatura en pantalla minima hacia otro lado para que se superponga
- [x] incorporar los hovers tooltip del clima al calidad del aire
- [ ] añadir utilidades en las demas secciones
~~- [ ] nuevamente insisto en optimizar el renderizado e investigar pq exactamente sucede (supongo q es por las tarjetas y el campo vectorial del viento a nivel pais)~~
- [x] corregir el campo vectorial del viento ya que se ve como grilla uniforme
- [x] investigar si se puede usar apis para no calcular datos pesados 
- [ ] hacer merge con branch_alonso
- [ ] diseño UI/UX (favor de hacerlo en otra rama con el merge listo)
- [ ] probar el modo servidor/visualizacion
- [ ] hacer el modo celular
- [ ] ajustar la informacion (quitar el mucho texto e informacion irrelevante)
- [ ] verificar la version movil (celular)
- implementar rutas en base a calidad del aire

# cambios

usar dos pc para poder visualizar y computar separado

todo esto fue redactado por IA

```
PC de cómputo (data_server.py)  ──  http://IP:8100/api/...  ──▶  PC de visualización (main.py, TC_DATA_SOURCE=remote)
  simula + IDW de las 17 regiones                                  solo pide los datos y dibuja
  deja cada región ya serializada y comprimida                     (no calcula nada)
```

**PC de cómputo** (Linux/macOS o Windows, igual):
```bash
python data_server.py
```
Escucha en `0.0.0.0:8100`, calcula las 17 regiones al arrancar (~1,5 s) y las recalcula solo al cambiar la hora.
Cada petición es entregar bytes (~5 ms). Variables: `TC_DATA_HOST`, `TC_DATA_PORT`.

**PC de visualización:**
```
# Linux / macOS
TC_DATA_SOURCE=remote TC_DATA_URL=http://192.168.1.50:8100 python main.py
# Windows (PowerShell)
$env:TC_DATA_SOURCE="remote"; $env:TC_DATA_URL="http://192.168.1.50:8100"; python main.py
```
Sin esas variables la app calcula todo ella misma (modo `local`, el de siempre). El navbar indica la fuente
("Datos simulados · remoto 192.168.1.50:8100").

| Variable | Por defecto | Para qué |
|---|---|---|
| `TC_DATA_SOURCE` | `local` | `local` calcula aquí; `remote` pide los datos al otro PC |
| `TC_DATA_URL` | `http://127.0.0.1:8100` | dirección del PC de cómputo |
| `TC_DATA_FALLBACK` | `1` | si el remoto cae, calcular localmente (`0` = fallar con error claro) |
| `TC_REMOTE_TIMEOUT` | `8` | segundos de espera por petición de datos |
| `TC_HOST` / `TC_PORT` | `127.0.0.1` / `8050` | dónde escucha el dashboard (`0.0.0.0` para abrirlo desde otro equipo) |

- La **hora la manda el PC de cómputo** (el dashboard le pregunta la clave vigente), así que no importan diferencias de reloj ni de zona horaria entre los equipos.
- Ambos PCs necesitan la carpeta `data/` (catálogo, GeoJSON y la cabecera del CSV) y el mismo código.
- Si el remoto no responde, se reintenta cada 30 s (no se espera el timeout en cada clic) y se avisa en el log (`tablero.data`).
- Sin autenticación: pensado para una red local de demo. No exponer el puerto 8100 a internet.

## viento (Open-Meteo)
Las flechas del mapa de Clima son **viento real** de [Open-Meteo](https://open-meteo.com/) (datos CC BY 4.0, uso no
comercial en el plan gratuito), no simulado. Diseño para gastar poca cuota (`src/wind.py`):
una petición por región con todas las ubicaciones, solo velocidad y dirección a 10 m, una celda cada 0,2° (en Chile
Open-Meteo usa modelos globales de 9 a 25 km), bajo demanda y con caché de 1 hora, y un tope diario de seguridad.
Si no hay red, o con `TC_WIND=off`, el mapa se dibuja sin flechas.

| Variable | Por defecto | Para qué |
|---|---|---|
| `TC_WIND` | `openmeteo` | `off` apaga el viento (100 % simulado) |
| `TC_WIND_URL` | API de Open-Meteo | otra URL, p. ej. `tools/open_meteo_falso.py` para demos sin internet |
| `TC_WIND_GRID` | `0.2` | tamaño de celda en grados |
| `TC_WIND_DAILY_BUDGET` | `8000` | ubicaciones por día (el plan gratuito permite 10.000) |

`python tools/probar_viento.py` comprueba desde tu equipo que la API responde.

## desactivado por ahora
- `PAIS-OFF`: nivel País del mapa de Clima (`pages/clima.py`, `src/data.py`), comentado, no borrado. Era lento: 346 comunas, mapa de 1,8 MB.

Guía paso a paso para correrlo: ver `TUTORIAL.md`.

## pendiente

- [x] que el mapa tenga zonas de calor en base a la calidad del aire (por mejorar precision)
- [x] que se pueda expandir tanto el mapa a pantalla completa (del dash) para visualizarlo mejor (si se pueden ver las otras metricas como hover mejor [aun no se pueden ver las metricas como hovers o tooltips como se llamen]) 
- [x] lo mismo para las tablas, graficos etc pero sin hovers
- [x] corregir el estilo del boton de seleccionar region
- cambiar la paleta de colores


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


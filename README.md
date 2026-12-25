# Gale

El Ministerio del Medio Ambiente publica en SINCA las mediciones de cada estación de calidad del aire, por lo que hay que
saber cuál es la más cercana y qué significan sus concentraciones. Gale es una aplicación web que lo resuelve para 345
comunas de Chile: muestra cómo están el aire y el clima, y qué conviene hacer con esas condiciones, como salir a entrenar,
ventilar la casa o usar mascarilla.

El aire corresponde a la estación más cercana de la región, clasificada con la escala oficial de Gestión de Episodios
Críticos (GEC). Al lado se muestra el mismo aire frente a la guía de la Organización Mundial de la Salud y en el índice de
la EPA de Estados Unidos, que son más exigentes que la escala chilena. Donde no hay estación, como en Arica y Parinacota, se usa una estimación del modelo CAMS que aparece
siempre como «estimado», aunque cabe aclarar que es gruesa: en diciembre de 2026, frente a 85 estaciones, siguió bien la
variación del ozono durante el día (r = 0,71), con unos 13 ppb de más, y acertó poco hora a hora en MP2,5
(r = 0,25). Todavía no se ha probado con episodios de invierno. Los datos de SINCA son preliminares.

| Claro | Oscuro |
|---|---|
| ![Inicio en modo claro](docs/capturas/inicio-claro.webp) | ![Inicio en modo oscuro](docs/capturas/inicio-oscuro.webp) |
| ![Mapa de la calidad del aire en modo claro](docs/capturas/mapa-claro.webp) | ![Mapa de la calidad del aire en modo oscuro](docs/capturas/mapa-oscuro.webp) |
| ![Bitácora de una cuenta de prueba en modo claro](docs/capturas/bitacora-claro.webp) | ![Bitácora de una cuenta de prueba en modo oscuro](docs/capturas/bitacora-oscuro.webp) |
| ![Tu aire, de una cuenta de prueba, en modo claro](docs/capturas/aire-claro.webp) | ![Tu aire, de una cuenta de prueba, en modo oscuro](docs/capturas/aire-oscuro.webp) |

<p align="center">
  <img src="docs/capturas/celular-inicio-claro.webp" width="260" alt="Inicio en un celular, modo claro">
  <img src="docs/capturas/celular-inicio-oscuro.webp" width="260" alt="Inicio en un celular, modo oscuro">
</p>

Las salidas de la bitácora son de una cuenta de prueba.

## Uso

- **Inicio** tiene la recomendación del día para tu comuna, el clima de ahora y los próximos 3 días.
- **Mapa** compara las comunas de una región por temperatura, calidad del aire y ozono, y permite ver qué estaciones están
  transmitiendo. Sobre la temperatura, el viento se mueve hacia donde sopla; con **V** queda en flechas fijas.
- **Mi bitácora** guarda caminatas, trekkings y trotes con el MP2,5 que se respiró en cada uno, y propone 33 rutas de
  senderismo del Gran Santiago ordenadas por el aire de ese momento.

Las cifras están detrás de cada recomendación: se ven al mantener **Shift** o al pulsar **D**, y con **?** aparecen todos
los atajos. La dosis de MP2,5 de la bitácora es una estimación y no sirve para calcular un riesgo de enfermar, mientras
que la equivalencia en cigarrillos de Inicio sigue la regla de Berkeley Earth, según la cual un día con 22 µg/m³ de MP2,5
equivale en riesgo de muerte prematura a fumar un cigarrillo.

## Funcionamiento

```mermaid
flowchart LR
    sinca[("SINCA<br/>aire medido<br/>cada hora")]:::fuente
    cams[("CAMS<br/>aire estimado<br/>cada 12 h")]:::fuente
    meteo[("Open-Meteo<br/>clima<br/>cada 6 h")]:::fuente

    sinca --> promedio["Promedio de 24 h<br/>de MP10 y MP2,5<br/>en cada estación"]:::paso
    promedio --> region{{"¿Hay estación<br/>en la región?"}}:::pregunta
    region -->|sí| cercana["Estación más cercana,<br/>con aviso si está<br/>a más de 25 km"]:::paso
    region -->|no| estimado["Aire estimado<br/>en la comuna"]:::paso
    cams --> estimado
    cercana --> gec["Condición GEC:<br/>la peor entre<br/>MP10 y MP2,5"]:::paso
    estimado --> gec
    gec --> comuna(["Recomendación<br/>para la comuna"]):::fuente
    meteo --> comuna

    classDef fuente fill:#0b2a4a,stroke:#8b8377,color:#ffffff
    classDef paso fill:#1c2530,stroke:#8b8377,color:#ffffff
    classDef pregunta fill:#1c2530,stroke:#e6e0d5,color:#ffffff
```

Se clasifica con la peor de las dos condiciones para que un episodio de MP2,5 no quede oculto por un MP10 bajo.

## Instalación

Requiere [uv](https://github.com/astral-sh/uv) y make.

```bash
git clone https://github.com/xspark21/gale.git
cd gale
make instalar
make datos
make app
```

La aplicación queda en http://127.0.0.1:8050. Los datos no se actualizan solos, así que hay que repetir `make datos`; se
puede hacer cada hora, porque el pronóstico solo se vuelve a pedir cuando hay uno nuevo y así no se agota el cupo gratuito
de Open-Meteo.

Para dejarla en un servidor, `deploy/systemd/` trae la aplicación con gunicorn y los temporizadores de la descarga, el
chequeo de salud y el respaldo de la bitácora. Supone el proyecto en `/opt/tablero-clima` y las variables en
`/etc/tablero-clima.env`, con un ejemplo en la misma carpeta:

| Variable | Para qué |
|---|---|
| `TC_SECRET_KEY` | firma la sesión de la bitácora; sin ella se crea una en `data/estado/` |
| `TC_HOST`, `TC_PORT` | dirección del servidor, por defecto 127.0.0.1:8050 |
| `NOMINATIM_UA` | nombre y contacto con que el buscador de lugares se identifica ante Nominatim, como exige su política |
| `TC_ALERTA_URL` | dirección que recibe los avisos cuando los datos se atrasan |
| `TC_OBS_DB`, `TC_PRONOSTICO_DB`, `TC_BITACORA_DB` | otra ubicación para cada base de datos |
| `TC_LOG_FORMATO`, `TC_LOG_NIVEL` | registros en `json` y su nivel, por defecto texto e `INFO` |

Las pruebas se ejecutan con `make todo`, y `make simular` abre la aplicación con un episodio de contaminación inventado
para ver cómo cambia.

## Estructura

```bash
.
├── main.py
├── Makefile
├── pyproject.toml
├── pages/
│   ├── inicio.py
│   ├── mapa.py
│   └── bitacora.py
├── src/
│   ├── datos/
│   ├── dominio/
│   └── ui/
├── assets/
│   ├── css/
│   ├── js/
│   ├── iconos/
│   └── fonts/
├── scripts/
│   ├── datos.py
│   ├── salud.py
│   ├── respaldo.py
│   ├── rutas.py
│   └── geo.py
├── data/
│   ├── catalogo/
│   └── geo/
├── deploy/
│   └── systemd/
├── docs/
│   └── capturas/
└── tests/
```

## Fuentes

- Calidad del aire medida: [SINCA](https://sinca.mma.gob.cl), Ministerio del Medio Ambiente.
- Clima y pronóstico: [Open-Meteo](https://open-meteo.com). Aire estimado: Copernicus Atmosphere Monitoring Service (CAMS),
  a través de Open-Meteo.
- Rutas, mapa base y búsqueda de lugares: © colaboradores de [OpenStreetMap](https://www.openstreetmap.org/copyright), con
  licencia ODbL.
- División comunal: [Biblioteca del Congreso Nacional](https://www.bcn.cl/siit/mapas_vectoriales).
- Guías de MP2,5, MP10, ozono y NO₂: Organización Mundial de la Salud, *Global air quality guidelines* (2021).
- Índice de calidad del aire de la EPA: [40 CFR 58, apéndice G](https://www.law.cornell.edu/cfr/text/40/appendix-G_to_part_58), con los cortes de 2024.
- Equivalencia en cigarrillos: R. A. Muller y E. A. Muller, [*Air Pollution and Cigarette Equivalence*](https://berkeleyearth.org/air-pollution-and-cigarette-equivalence/),
  Berkeley Earth (2015), con base en R. A. Rohde y R. A. Muller, [*Air Pollution in China: Mapping of Concentrations
  and Sources*](https://doi.org/10.1371/journal.pone.0135749), PLOS ONE (2015).

## Licencia

El repositorio tiene licencia [MIT](LICENSE), salvo `data/catalogo/rutas.geojson`, que se generó a partir de
OpenStreetMap y está bajo la [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/), y la tipografía Inter de
`assets/fonts/`, que está bajo la [SIL OFL 1.1](assets/fonts/OFL.txt). Los polígonos de `data/geo/` se elaboraron con la
división comunal de la BCN, que autoriza su uso citando la fuente.

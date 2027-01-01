# Gale

Gale es una aplicación web para ver cómo están el aire y el clima en las comunas de Chile, y qué conviene hacer con esas condiciones, como entrenar afuera, ventilar la casa o usar mascarilla. Usa las mediciones de calidad del aire que publica el Ministerio del Medio Ambiente en SINCA y el pronóstico de Open-Meteo.

| Claro | Oscuro |
|---|---|
| ![Inicio en modo claro, con la temperatura de la Región Metropolitana](docs/capturas/inicio-claro.webp) | ![Inicio en modo oscuro, con la temperatura de la Región Metropolitana](docs/capturas/inicio-oscuro.webp) |
| ![Mapa del MP2,5 en modo claro](docs/capturas/mapa-claro.webp) | ![Mapa del MP2,5 en modo oscuro](docs/capturas/mapa-oscuro.webp) |
| ![Bitácora en modo claro](docs/capturas/bitacora-claro.webp) | ![Bitácora en modo oscuro](docs/capturas/bitacora-oscuro.webp) |
| ![Tu aire en modo claro](docs/capturas/aire-claro.webp) | ![Tu aire en modo oscuro](docs/capturas/aire-oscuro.webp) |

<p align="center">
  <img src="docs/capturas/celular-inicio-claro.webp" width="260" alt="Inicio en un celular, modo claro">
  <img src="docs/capturas/celular-inicio-oscuro.webp" width="260" alt="Inicio en un celular, modo oscuro">
</p>

Las capturas muestran los datos del 31 de diciembre de 2026 a las 16:00, y las salidas de la bitácora son de una cuenta de prueba.

## Uso

| Sección | Para saber |
|---|---|
| Inicio | Cómo están el aire y el clima en una comuna, qué conviene hacer y el pronóstico de tres días |
| Mapa | Cómo cambian la temperatura, el aire, el MP2,5 y el ozono en una región o en todo el país, y qué estaciones están transmitiendo |
| Mi bitácora | Qué aire hubo el día de cada caminata, trekking o trote, y cuáles de 33 rutas de senderismo del Gran Santiago tienen menos MP2,5 |

Las recomendaciones se muestran sin cifras para que se entiendan de un vistazo, y los valores en que se basan aparecen con **Shift** apretado, o con **D** si se quieren dejar fijos. Con **?** se abre la lista de atajos.

En el menú de la paleta se elige entre modo claro y oscuro, y entre tres estilos de color, uno de ellos para daltonismo.

### Cómo leer los datos

El aire de una comuna es el de la estación más cercana, hasta 25 km, o el de una estación de la misma comuna si queda más lejos. Se clasifica con la escala chilena de Gestión de Episodios Críticos (GEC), y como es menos exigente que otras, al lado aparece el mismo aire frente a la guía de la Organización Mundial de la Salud y en el índice de la EPA de Estados Unidos. Con el botón **Mundo**, la condición, las recomendaciones y la capa Aire del mapa pasan a ese índice.

En las comunas sin una estación así, que al 31 de diciembre de 2026 eran 208 de 345 (no se incluye la Antártica), se muestra una estimación del modelo CAMS rotulada como «estimado». Comparada ese mes con las estaciones, siguió bien la variación del ozono durante el día (r = 0,70), aunque con unos 11 ppb de más, y se acercó poco al MP2,5 de 24 horas (r = 0,40). Como en esos días el aire medido fue siempre bueno, falta saber qué tan útil es en los episodios de invierno.

Las cifras de MP2,5 y MP10 son promedios de las últimas 24 horas que calcula SINCA, de modo que un aumento repentino tarda en notarse. Son datos preliminares, por lo que también pueden corregirse después.

En la capa MP2,5 del mapa, los números son mediciones y el color entre una estación y otra es una estimación según la distancia. La temperatura viene del modelo de Open-Meteo y se ajusta con la altura del terreno, ya que una misma comuna puede tener valle y cordillera.

El MP2,5 de una salida de la bitácora es el promedio de ese día en la estación o el modelo, y no indica cuánto respiró la persona. Si no hay datos de ese día, la salida se guarda sin ellos.

La equivalencia en cigarrillos que aparece en Inicio es la de Berkeley Earth, en la que pasar un día con 22 µg/m³ de MP2,5 tiene un riesgo de muerte prematura similar al de fumar un cigarrillo.

## Funcionamiento

```mermaid
flowchart LR
    sinca[("SINCA<br/>aire medido<br/>cada hora")]:::fuente
    cams[("CAMS<br/>aire estimado<br/>cada 12 h")]:::fuente
    meteo[("Open-Meteo<br/>clima<br/>cada 6 h")]:::fuente

    sinca --> promedio["MP10 y MP2,5<br/>de cada estación,<br/>promedio de 24 h"]:::paso
    promedio --> region{{"¿Hay estación<br/>a 25 km o menos,<br/>o en la comuna?"}}:::pregunta
    region -->|sí| cercana["Estación<br/>más cercana"]:::paso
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

La condición es la peor de las dos porque el MP2,5 puede estar alto aunque el MP10 esté bajo. Las estaciones que solo miden MP10 no se usan para clasificar una comuna, pero cuando una llega a Alerta y está peor que la condición que se muestra, aparece un aviso en la comuna donde está.

## Instalación

Requiere [uv](https://github.com/astral-sh/uv) y make. La aplicación todavía no está publicada en internet, por lo que se usa en el computador donde se instala:

```bash
git clone https://github.com/xspark21/gale.git
cd gale
make instalar
make datos
make app
```

Para actualizar las mediciones se repite `make datos`, que se puede ejecutar cada hora sin agotar el cupo gratuito de Open-Meteo, ya que el pronóstico solo se descarga cuando hay uno nuevo. Con `make simular` se abre con un episodio de contaminación inventado, y `make` sin argumentos muestra los demás comandos.

### En un servidor

En `deploy/systemd/` están los servicios para dejar la aplicación con gunicorn y programar la descarga de datos, el chequeo de salud y el respaldo de la bitácora. Están escritos para un proyecto en `/opt/tablero-clima` con las variables en `/etc/tablero-clima.env`, y en la misma carpeta hay un ejemplo de ese archivo.

| Variable | Para qué |
|---|---|
| `TC_SECRET_KEY` | Firmar la sesión de la bitácora; sin ella se crea una en `data/estado/` |
| `TC_HOST`, `TC_PORT` | Dirección y puerto del servidor |
| `NOMINATIM_UA` | Nombre y contacto del buscador de lugares, que Nominatim exige en su política de uso |
| `TC_ALERTA_URL` | Dirección que recibe los avisos cuando los datos se atrasan |
| `TC_OBS_DB`, `TC_PRONOSTICO_DB`, `TC_BITACORA_DB` | Otra ubicación para cada base de datos |
| `TC_LOG_FORMATO`, `TC_LOG_NIVEL` | Registros en `json` y su nivel, por defecto texto e `INFO` |

## Estructura

```bash
gale/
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
│   ├── relieve.py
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

- Ministerio del Medio Ambiente. *Sistema de Información Nacional de Calidad del Aire (SINCA)*, mediciones por estación. <https://sinca.mma.gob.cl>
- [Open-Meteo](https://open-meteo.com), clima y pronóstico, y a través suyo el aire estimado del Copernicus Atmosphere Monitoring Service (CAMS).
- © colaboradores de [OpenStreetMap](https://www.openstreetmap.org/copyright), rutas, mapa base y búsqueda de lugares, con licencia ODbL.
- Mapzen. [*Terrain Tiles*](https://registry.opendata.aws/terrain-tiles/), altura del terreno, con datos SRTM y GMTED2010 del U.S. Geological Survey y ETOPO1 de la NOAA.
- Biblioteca del Congreso Nacional de Chile (BCN). *Mapas vectoriales*, división comunal. <https://www.bcn.cl/siit/mapas_vectoriales>
- Organización Mundial de la Salud (2021). *Global air quality guidelines*, guías de MP2,5, MP10, ozono y NO₂.
- U.S. Environmental Protection Agency. [40 CFR 58, apéndice G](https://www.law.cornell.edu/cfr/text/40/appendix-G_to_part_58), índice de calidad del aire con los cortes de 2024.
- Muller, R. A. y Muller, E. A. (2015). [*Air Pollution and Cigarette Equivalence*](https://berkeleyearth.org/air-pollution-and-cigarette-equivalence/). Berkeley Earth.
- Rohde, R. A. y Muller, R. A. (2015). [*Air Pollution in China: Mapping of Concentrations and Sources*](https://doi.org/10.1371/journal.pone.0135749). PLOS ONE.

## Licencia

El código está bajo licencia [MIT](LICENSE), que no cubre los datos. Las rutas de `data/catalogo/rutas.geojson` se generaron a partir de OpenStreetMap y están bajo la [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/), y los polígonos de `data/geo/` se elaboraron con la división comunal de la BCN, que autoriza su uso citando la fuente. La tipografía Inter se distribuye con su propia licencia, la [SIL Open Font License](assets/fonts/OFL.txt).

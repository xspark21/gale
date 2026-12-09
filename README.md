## Use

```bash
git clone https://github.com/xspark21/tarea-4.git
uv run python -m scripts.simulacion
uv run main.py
```

# main 0.3.0

## integrado desde branch_jp

Se incorporó el trabajo de `branch_jp` sobre esta rama (sin quitar nada de lo de arriba):

- **Hoy** (`/hoy`): pronóstico GEC y recomendaciones para la población (`src/boletin/prototipo.py`, `data/estado/estado.json`, `data/catalogo/escenarios.json`, `scripts/enviar_escenario.py`).
- **Mi Bitácora** (`/bitacora`): registros por usuario y estimación de exposición (`src/dominio/bitacora.py`, `src/dominio/exposicion.py`, `data/estado/bitacora.json`).
- **Modo «En lenguaje diario» / «Detalle técnico»** (`src/ui/modo.py`, `src/dominio/interpretacion.py`), mascota reactiva (`src/ui/mascota.py`) y mapa por condición GEC (`src/ui/choropleth.py`, `src/boletin/gec.py`).
- Clima y Aire conservan lo de esta rama (IDW por comuna, viento Open-Meteo, tarjetas con Shift, servidor de datos remoto) con el diseño de jp.
- Pruebas de la clasificación GEC: `uv run --with pytest pytest tests`.


## pendiente para finalizar

- [ ] diseño UI/UX (favor de hacerlo en otra rama con el merge listo)
- [ ] probar el modo servidor/visualizacion
- [ ] hacer el modo celular
- [ ] ajustar la informacion: tableros, notas, graficos (quitar informacion innecesaria y redundante)
- [ ] implementar rutas en base a calidad del aire
- [ ] investigar si se puede hacer seguimiento de gps y guardarlo en la app

# Referencias

- División comunal: polígonos de las comunas de Chile, https://www.bcn.cl/siit/mapas_vectoriales


## Use

```bash
uv sync
uv run main.py
```

# About

version preliminar de la tarea 4 por lo que es solo un ejemplo propuesto. como aun estamos escogiendo tema, pensé en hacer una maqueta para poder dar visibilidad a la idea, por lo pronto estoy de acuerdo con que hay que darle un poco mas de vida y color para acentuar informacion importante. lo deje en un estilo minimalista para que sea facil de editar, al menos mentalmente.

## structure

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

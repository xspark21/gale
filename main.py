"""App unificada: red técnica (Inicio, Clima, Aire), vista pública «Hoy» (pronóstico GEC) y Mi Bitácora en un solo servidor."""
import logging
import os

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)  # data/, assets/, pages/ y estado.json se resuelven siempre desde la carpeta del proyecto
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

from dash import Dash, Input, Output  # noqa: E402

import prototipo_calidad_aire1 as boletin  # noqa: E402
from src import modo  # noqa: E402
from src.layout import INDEX_STRING, create_layout  # noqa: E402

FONTS = (
    "https://fonts.googleapis.com/css2?"
    "family=Source+Sans+3:wght@400;500;600;700&family=Source+Serif+4:wght@500;600&display=swap"
)

app = Dash(
    __name__,
    use_pages=True,
    pages_folder="pages",
    assets_folder="assets",
    external_stylesheets=[FONTS],
    title="Red de monitoreo",
    suppress_callback_exceptions=True,
    meta_tags=[{"name": "viewport", "content": "width=device-width, initial-scale=1"}],
)

# Colores de condición GEC (fuente única: ESTILO) + inicialización temprana de data-theme para evitar flash blanco
_head_inject = (
    f"<style>{boletin.COND_VARS}</style>"
    "<script>"
    "(function(){"
    "try{"
    "var raw=localStorage.getItem('theme');"
    "var t=raw?JSON.parse(raw):'light';"
    "if(t!=='dark'&&t!=='light')t='light';"
    "document.documentElement.setAttribute('data-theme',t);"
    "}catch(e){document.documentElement.setAttribute('data-theme','light');}"
    "})();"
    "</script>"
)
app.index_string = INDEX_STRING.replace("</head>", _head_inject + "</head>", 1)
if _head_inject not in app.index_string:
    logging.warning("INDEX_STRING no tiene </head>: faltan las variables --c-* y la inicialización de tema.")

app.layout = modo.integrar(create_layout())  # añade el selector «Usuario usual / técnico» y su Store de sesión
modo.registrar(app)
boletin.registrar(app)  # /api/estado, /api/escenarios/<nombre> y los callbacks de «Hoy»

# Sincroniza el store nativo `theme` de src/layout.py con el atributo `data-theme` en <html> y #app-shell
app.clientside_callback(
    """
    function(t) {
        const theme = (t === 'dark' || t === 'light') ? t : 'light';
        document.documentElement.setAttribute('data-theme', theme);
        return theme;
    }
    """,
    Output("app-shell", "data-theme"),
    Input("theme", "data"),
)

server = app.server


def _debug(host: str) -> bool:
    v = os.environ.get("TC_DEBUG")
    if v is not None:
        return v == "1"
    return host in ("127.0.0.1", "localhost", "::1")  # el depurador de Werkzeug ejecuta código: no activarlo al exponer el servidor


if __name__ == "__main__":
    host = os.environ.get("TC_HOST", "127.0.0.1")
    app.run(host=host, port=int(os.environ.get("TC_PORT", "8050")), debug=_debug(host))
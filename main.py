import logging
import os

from dash import Dash

from src.layout import INDEX_STRING, create_layout

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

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
)
app.index_string = INDEX_STRING
app.layout = create_layout  # función: se evalúa en cada carga y data-key parte con la hora vigente
server = app.server

if __name__ == "__main__":
    app.run(
        debug=os.getenv("TC_DEBUG", "1") == "1",
        host=os.getenv("TC_HOST", "127.0.0.1"),   # 0.0.0.0 para abrirlo desde otro equipo de la red
        port=int(os.getenv("TC_PORT", "8050")),
    )

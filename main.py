import os
import secrets

from src.registro import configurar

configurar()

from dash import Dash, Input, Output
from flask import Response, abort, request

from src.datos.geo import geojson_de, geojson_pais, normalizar
from src.dominio import campo
from src.dominio.clima_comunal import comunas_de
from src.dominio.lugares import NOMBRE_REGION, PAIS
from src.paths import SECRET_KEY_FILE
from src.ui import imagen
from src.ui.layout import INDEX_STRING, create_layout
from src.ui.tema import css_colores

app = Dash(
    __name__,
    use_pages=True,
    pages_folder="pages",
    assets_folder="assets",
    title="Gale",
    suppress_callback_exceptions=True,
    compress=True,
    meta_tags=[{"name": "viewport", "content": "width=device-width, initial-scale=1"}],
)

app.index_string = INDEX_STRING.replace("</head>", f"<style>{css_colores()}</style></head>", 1)


def _clave_secreta() -> str:
    if os.environ.get("TC_SECRET_KEY"):
        return os.environ["TC_SECRET_KEY"]
    if SECRET_KEY_FILE.exists():
        return SECRET_KEY_FILE.read_text().strip()
    SECRET_KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
    clave = secrets.token_hex(32)
    SECRET_KEY_FILE.write_text(clave)
    SECRET_KEY_FILE.chmod(0o600)
    return clave


app.layout = create_layout  # función: así data-key se lee en cada carga
app.server.secret_key = _clave_secreta()
app.server.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")

app.clientside_callback(
    """
    function(t) {
        const theme = t === 'dark' ? 'dark' : 'light';
        document.documentElement.setAttribute('data-theme', theme);
        return theme;
    }
    """,
    Output("app-shell", "data-theme"),
    Input("theme", "data"),
)

server = app.server


@server.get("/geo/<region>.json")
def poligonos(region: str) -> Response:
    claves = frozenset(comunas_de(region)["comuna"].map(normalizar))
    if not claves:
        abort(404)
    cuerpo = geojson_pais() if region == PAIS else geojson_de(claves)
    # la URL lleva la versión del archivo: el navegador puede guardarla sin volver a preguntar
    return Response(cuerpo, mimetype="application/json",
                    headers={"Cache-Control": "public, max-age=31536000, immutable"})


@server.get("/campo/<cual>/<region>.png")
def imagen_campo(cual: str, region: str) -> Response:
    if cual not in campo.CAMPOS or region not in (PAIS, *NOMBRE_REGION):
        abort(404)
    cuerpo = imagen.de(cual, region, request.args.get("tema"), request.args.get("estilo"))
    if cuerpo is None:
        abort(404)
    # una página abierta de antes puede pedir una versión que ya pasó: recibe la de ahora, pero no la guarda como si fuera esa
    guardar = request.args.get("v") == campo.version(cual)
    return Response(cuerpo, mimetype="image/png",
                    headers={"Cache-Control": "public, max-age=31536000, immutable" if guardar else "no-store"})


if __name__ == "__main__":
    host = os.environ.get("TC_HOST", "127.0.0.1")
    # sin debug: el depurador de Werkzeug ejecuta código arbitrario si el servidor queda expuesto
    app.run(host=host, port=int(os.environ.get("TC_PORT", "8050")), debug=False)

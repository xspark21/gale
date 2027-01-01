import logging

import dash
from dash import ALL, Input, Output, State, callback, clientside_callback, ctx, dcc, html

from src.datos import simulacion
from src.datos.series import data_key, hay_datos, region_por_defecto
from src.dominio import campo, comuna
from src.ui.iconos import boton, icono
from src.ui.tema import ESTILOS

log = logging.getLogger(__name__)

MARCA = "Gale"

INDEX_STRING = """<!DOCTYPE html>
<html lang="es" data-theme="light" data-estilo="verde">
<head>
{%metas%}
<title>{%title%}</title>
{%favicon%}
{%css%}
<script>try{var t=localStorage.getItem('tc-theme')||'light';document.documentElement.setAttribute('data-theme', t==='light'?'light':'dark');var s=localStorage.getItem('tc-estilo');if(ESTILOS.indexOf(s)>=0)document.documentElement.setAttribute('data-estilo', s);}catch(e){}</script>
</head>
<body>
{%app_entry%}
<footer>{%config%}{%scripts%}{%renderer%}</footer>
</body>
</html>""".replace("ESTILOS.", f"{[*ESTILOS]}.")


def navbar() -> html.Header:
    paginas = sorted(dash.page_registry.values(), key=lambda p: p["order"])
    links = [
        dcc.Link(p["name"], href=p["relative_path"], id={"type": "nav-link", "path": p["relative_path"]},
                 className="nav-link")
        for p in paginas
    ]
    return html.Header(className="navbar", children=[
        html.Div(className="nav-left", children=[
            dcc.Link(MARCA, href="/", className="brand"),
            html.Nav(links, className="nav-links", **{"aria-label": "Navegación principal"}),
        ]),
        html.Div(className="nav-right", children=[
            _aviso_simulacion(),
            selector_escala(),
            boton("teclado", "Atajos de teclado (?)", "nav-ico", **{"data-accion": "atajos"}),
            menu_apariencia(),
        ]),
    ])


def selector_escala() -> html.Div:
    return html.Div([
        html.Button("Chile", id="escala-chile", className="seg on", n_clicks=0, type="button",
                    title="Escala oficial chilena GEC (M para cambiar)"),
        html.Button("Mundo", id="escala-mundo", className="seg", n_clicks=0, type="button",
                    title="Índice de la EPA de EE. UU., el que usa IQAir (M para cambiar)"),
    ], className="seg-group escala-sel", role="group", **{"aria-label": "Escala para mostrar el aire"})


def menu_apariencia() -> html.Details:
    return html.Details([
        html.Summary(icono("paleta"), className="btn-ico nav-ico", title="Apariencia", **{"aria-label": "Apariencia"}),
        html.Div([
            html.Div([html.Button([icono(ico), nombre], id=f"tema-{t}", className="seg", n_clicks=0, type="button")
                      for t, ico, nombre in (("light", "sol", "Claro"), ("dark", "luna", "Oscuro"))],
                     className="seg-group", role="group", **{"aria-label": "Tema"}),
            html.Div([html.Button([html.I(className="muestra", **{"data-estilo": e}), nombre, icono("check")],
                                  id={"type": "estilo-btn", "id": e}, className="menu-item estilo-btn", n_clicks=0, type="button")
                      for e, nombre in ESTILOS.items()], role="group", **{"aria-label": "Colores"}),
        ], className="menu-lista"),
    ], className="menu menu-apariencia")


def _aviso_simulacion() -> html.Div | None:
    esc = simulacion.escenario()
    if not esc:
        return None
    nombre = simulacion.NOMBRE[esc]
    return html.Div([html.Span(className=f"punto-cond c-{nombre.lower()}"), f"Simulación: {nombre}"],
                    className="sim-aviso", role="status",
                    title=f"Episodio de {nombre} inventado a partir de las mediciones reales (TC_SIMULAR). "
                          "No son datos reales y la bitácora no guarda salidas.")


def _sin_datos(motivo: str) -> html.Div:
    return html.Div(id="app-shell", className="app", children=[
        html.Main(className="view", children=[
            html.H1("Sin observaciones", className="home-title"),
            html.P(motivo, className="home-text"),
            html.P("Descárgalas con «make datos» y recarga la página.", className="notes"),
        ]),
    ])


def clave_pantalla() -> str:
    """Cambia con una medición nueva, un pronóstico nuevo o al pasar la hora: la temperatura mostrada es la de ahora."""
    return f"{data_key()}-{campo.version('temp')}"


def create_layout() -> html.Div:
    if not hay_datos():
        return _sin_datos("Todavía no hay observaciones descargadas.")
    try:
        region_por_defecto()
    except Exception as exc:  # noqa: BLE001
        log.exception("No se pudieron leer las observaciones")
        return _sin_datos(f"No se pudieron leer las observaciones: {exc}")
    return html.Div(id="app-shell", className="app", children=[
        dcc.Interval(id="refresh", interval=60_000, n_intervals=0),
        dcc.Store(id="data-key", storage_type="memory", data=clave_pantalla()),
        dcc.Store(id="theme", storage_type="memory"),
        dcc.Store(id="estilo", storage_type="memory"),
        dcc.Store(id="comuna", storage_type="local", data=comuna.POR_DEFECTO),
        dcc.Store(id="escala", storage_type="local", data="chile"),
        dcc.Store(id="region", storage_type="memory"),
        dcc.Store(id="regiones-comuna", storage_type="memory", data=regiones_por_comuna()),
        navbar(),
        html.Main(dash.page_container, className="page"),
        atajos(),
        html.Div(id="toast", className="toast", role="status", **{"aria-live": "polite"}),
    ])


ATAJOS = {
    "Inicio y Mapa": [
        ("F", "Mapa en pantalla completa (otra vez F o Esc para volver)"),
        ("Esc", "Cerrar fichas, menús y la pantalla completa"),
        ("1 a 5", "Capa: temperatura, aire, MP2,5, ozono, estaciones"),
        ("/", "Buscar una comuna"),
        ("L", "Ir a mi ubicación"),
        ("R", "Cambiar de región en el mapa"),
        ("N", "Ver todo Chile o volver a la región"),
        ("E", "Esconder o mostrar la leyenda del mapa"),
        ("C", "Volver a la comuna en el mapa"),
        ("V", "Detener o mover el viento en la capa de temperatura"),
        ("M", "Ver el aire en la escala chilena o en la mundial"),
        ("T", "Datos técnicos de la comuna"),
        ("Shift", "Ver las cifras mientras lo mantienes"),
        ("D", "Dejar las cifras siempre visibles"),
    ],
    "Mi bitácora": [
        ("N", "Nueva salida"),
        ("Ctrl ↵", "Guardar la salida"),
        ("1 · 2 · 3", "Salidas · rutas · tu aire"),
        ("← · →", "Mes anterior y siguiente"),
        ("/", "Buscar en tus salidas"),
        ("F · C", "Mapa en pantalla completa · ver todos tus lugares o rutas"),
        ("Esc", "Cerrar el formulario, la ficha del lugar o de la ruta, o la pantalla completa"),
    ],
    "En todas partes": [("P", "Ocultar o mostrar el panel junto al mapa (en tableta y computador)"), ("?", "Esta ayuda")],
}


def atajos() -> html.Div:
    grupos = []
    for titulo, filas in ATAJOS.items():
        grupos += [html.H3(titulo, className="atajos-grupo"),
                   html.Dl([html.Div([html.Dt(html.Kbd(k)), html.Dd(t)]) for k, t in filas])]
    return html.Div(id="atajos", className="atajos", children=html.Div([
        html.Div([html.H2("Atajos", className="hoja-titulo"),
                  boton("cerrar", "Cerrar (Esc)", **{"data-accion": "atajos"})], className="hoja-cab"),
        *grupos,
        html.P("El clic derecho abre menús con más opciones: en los mapas (seguir una comuna, ver una estación, "
               "registrar una salida en un punto) y en cada salida de tu bitácora.", className="bl-note"),
    ], className="atajos-caja", role="dialog", **{"aria-label": "Atajos de teclado"}))


clientside_callback(
    """
    function(claro, oscuro) {
        var raiz = document.documentElement, t = raiz.getAttribute('data-theme') === 'dark' ? 'dark' : 'light';
        if (claro || oscuro) {
            t = dash_clientside.callback_context.triggered_id === 'tema-dark' ? 'dark' : 'light';
            raiz.setAttribute('data-theme', t);
            try { localStorage.setItem('tc-theme', t); } catch (e) {}
        }
        var d = t === 'dark';
        return [t, d ? 'seg' : 'seg on', d ? 'seg on' : 'seg', String(!d), String(d)];
    }
    """,
    Output("theme", "data"),
    Output("tema-light", "className"),
    Output("tema-dark", "className"),
    Output("tema-light", "aria-pressed"),
    Output("tema-dark", "aria-pressed"),
    Input("tema-light", "n_clicks"),
    Input("tema-dark", "n_clicks"),
)

clientside_callback(
    """
    function(clics) {
        var c = dash_clientside.callback_context, raiz = document.documentElement, e = raiz.getAttribute('data-estilo');
        if (clics.some(Boolean) && c.triggered_id) {
            e = c.triggered_id.id;
            raiz.setAttribute('data-estilo', e);
            try { localStorage.setItem('tc-estilo', e); } catch (x) {}
        }
        var puestos = c.outputs_list[1].map(function (o) { return o.id.id === e; });
        return [e, puestos.map(function (p) { return 'menu-item estilo-btn' + (p ? ' is-on' : ''); }), puestos.map(String)];
    }
    """,
    Output("estilo", "data"),
    Output({"type": "estilo-btn", "id": ALL}, "className"),
    Output({"type": "estilo-btn", "id": ALL}, "aria-pressed"),
    Input({"type": "estilo-btn", "id": ALL}, "n_clicks"),
)


clientside_callback(
    """
    function(a, b, actual) {
        var t = (window.dash_clientside.callback_context.triggered[0] || {}).prop_id || '';
        if (!a && !b) return window.dash_clientside.no_update;
        var r = t.indexOf('mundo') > 0 ? 'mundo' : 'chile';
        return r === actual ? window.dash_clientside.no_update : r;
    }
    """,
    Output("escala", "data"),
    Input("escala-chile", "n_clicks"),
    Input("escala-mundo", "n_clicks"),
    State("escala", "data"),
    prevent_initial_call=True,
)

clientside_callback(
    "function(e) { var m = e === 'mundo'; return ['seg' + (m ? '' : ' on'), 'seg' + (m ? ' on' : ''), String(!m), String(m)]; }",
    Output("escala-chile", "className"),
    Output("escala-mundo", "className"),
    Output("escala-chile", "aria-pressed"),
    Output("escala-mundo", "aria-pressed"),
    Input("escala", "data"),
)


@callback(Output("data-key", "data"), Input("refresh", "n_intervals"), State("data-key", "data"))
def tick(_, current):
    key = clave_pantalla()
    return dash.no_update if key == current else key


def regiones_por_comuna() -> dict[str, str]:
    defecto = region_por_defecto()
    tabla = {o["comuna"]: None for o in comuna.opciones()}
    for nombre in tabla:
        c = comuna.buscar(nombre)
        tabla[nombre] = comuna.region_mapa(c.region) or defecto
    return {**tabla, "": tabla.get(comuna.POR_DEFECTO, defecto)}


# en el navegador y no en el servidor: dos respuestas en vuelo podían llegar desordenadas
clientside_callback(
    """
    function(nombre, tabla, actual) {
        var r = tabla[nombre] || tabla[""];
        return r === actual ? window.dash_clientside.no_update : r;
    }
    """,
    Output("region", "data"),
    Input("comuna", "data"),
    State("regiones-comuna", "data"),
    State("region", "data"),
)


@callback(
    Output({"type": "nav-link", "path": ALL}, "className"),
    Input("_pages_location", "pathname"),
)
def highlight_active_link(pathname):
    actual = pathname or "/"
    paths = [o["id"]["path"] for o in ctx.outputs_list]
    return ["nav-link active" if p == actual else "nav-link" for p in paths]

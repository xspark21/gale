"""Estructura general: barra de navegación superior, tema claro u oscuro y selección de estación."""
import dash
from dash import ALL, Input, Output, callback, clientside_callback, ctx, dcc, html

from src.data import DEFAULT_STATION, current_data, latest_rows

INDEX_STRING = """<!DOCTYPE html>
<html lang="es">
<head>
{%metas%}
<title>{%title%}</title>
{%favicon%}
{%css%}
<script>try{document.documentElement.setAttribute('data-theme', localStorage.getItem('tc-theme') || 'light');}catch(e){}</script>
</head>
<body>
{%app_entry%}
<footer>{%config%}{%scripts%}{%renderer%}</footer>
</body>
</html>"""


def navbar() -> html.Header:
    links = [
        dcc.Link(page["name"], href=page["relative_path"], id={"type": "nav-link", "path": page["relative_path"]},
                 className="nav-link")
        for page in sorted(dash.page_registry.values(), key=lambda p: p["order"])
    ]
    return html.Header(className="navbar", children=[
        dcc.Link("Red de monitoreo", href="/", className="brand"),
        html.Nav(links, className="nav-links"),
        html.Div(className="nav-right", children=[
            html.Span(id="stamp"),
            html.Span("Datos simulados"),
            html.Button("Modo oscuro", id="theme-toggle", className="toggle", n_clicks=0, type="button"),
        ]),
    ])


def create_layout() -> html.Div:
    return html.Div(className="app", children=[
        dcc.Interval(id="refresh", interval=60_000, n_intervals=0),
        dcc.Store(id="theme", storage_type="memory"),
        dcc.Store(id="station", storage_type="session", data=DEFAULT_STATION),
        navbar(),
        html.Main(dash.page_container, className="page"),
    ])


# Tema: se lee de localStorage al cargar y se invierte con cada clic. El valor queda en el Store "theme",
# que usan los callbacks de las páginas para redibujar las figuras.
clientside_callback(
    """
    function(n) {
        var t = 'light';
        try { t = localStorage.getItem('tc-theme') || 'light'; } catch (e) {}
        if (n) { t = (t === 'dark') ? 'light' : 'dark'; }
        try { localStorage.setItem('tc-theme', t); } catch (e) {}
        document.documentElement.setAttribute('data-theme', t);
        return [t, t === 'dark' ? 'Modo claro' : 'Modo oscuro'];
    }
    """,
    Output("theme", "data"), Output("theme-toggle", "children"), Input("theme-toggle", "n_clicks"),
)


@callback(Output("stamp", "children"), Input("refresh", "n_intervals"))
def update_stamp(_):
    return f"Medición {latest_rows(current_data())['timestamp'].max():%d-%m-%Y %H:%M}"


@callback(
    Output({"type": "nav-link", "path": ALL}, "className"),
    Input("_pages_location", "pathname"),
)
def highlight_active_link(pathname):
    paths = [o["id"]["path"] for o in ctx.outputs_list]
    return ["nav-link active" if p == (pathname or "/") else "nav-link" for p in paths]

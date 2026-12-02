"""Estructura general: barra de navegación superior, tema claro u oscuro y selección de región/estación."""
import dash
from dash import (
    ALL,
    Input,
    Output,
    State,
    callback,
    clientside_callback,
    ctx,
    dcc,
    html,
)

from src.data import (
    DEFAULT_REGION,
    DEFAULT_STATION,
    REGIONES,
    current_data,
    default_station_for,
    latest_rows,
)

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
            dcc.Dropdown(
                id="region-select",
                options=[{"label": r, "value": r} for r in REGIONES],
                value=DEFAULT_REGION,
                clearable=False,
                searchable=True,
                persistence=True,
                persistence_type="session",
            ),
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
        dcc.Store(id="map-focus", storage_type="memory", data={"station": DEFAULT_STATION, "seq": 1}),
        navbar(),
        html.Main(dash.page_container, className="page"),
    ])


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


@callback(
    Output("station", "data", allow_duplicate=True),
    Output("map-focus", "data", allow_duplicate=True),
    Input("region-select", "value"),
    State("map-focus", "data"),
    prevent_initial_call=True,
)
def sync_station_on_region(region, current_focus):
    st = default_station_for(region or DEFAULT_REGION)
    seq = (current_focus or {}).get("seq", 0) + 1
    return st, {"station": st, "seq": seq}


@callback(Output("stamp", "children"), Input("refresh", "n_intervals"), Input("region-select", "value"))
def update_stamp(_, region):
    return f"Medición {latest_rows(current_data(region or DEFAULT_REGION))['timestamp'].max():%d-%m-%Y %H:%M}"


@callback(
    Output({"type": "nav-link", "path": ALL}, "className"),
    Input("_pages_location", "pathname"),
)
def highlight_active_link(pathname):
    paths = [o["id"]["path"] for o in ctx.outputs_list]
    return ["nav-link active" if p == (pathname or "/") else "nav-link" for p in paths]

from dash import MATCH  # agrégalo a tus imports de dash

clientside_callback(
    """
    function(n, cls) {
        if (!n) return [window.dash_clientside.no_update, window.dash_clientside.no_update];
        const isExp = !(cls || '').includes('is-expanded');
        const nextCls = isExp ? (cls + ' is-expanded').trim() : cls.replace('is-expanded', '').trim();
        requestAnimationFrame(() => {
            const plot = document.querySelector('.panel.is-expanded .js-plotly-plot');
            if (plot && window.Plotly) window.Plotly.Plots.resize(plot);
        });
        return [nextCls, isExp ? '✕' : '⤢'];
    }
    """,
    Output({"type": "panel-box", "id": MATCH}, "className"),
    Output({"type": "expand-btn", "id": MATCH}, "children"),
    Input({"type": "expand-btn", "id": MATCH}, "n_clicks"),
    State({"type": "panel-box", "id": MATCH}, "className"),
    prevent_initial_call=True,
)
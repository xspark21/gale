"""Estructura general: barra de navegación superior, tema claro u oscuro y selección de región."""
from urllib.parse import parse_qs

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
    data_key,
    data_source_label,
    default_station_for,
    latest_rows,
)
from src.tips import build_bank

INDEX_STRING = """<!DOCTYPE html>
<html lang="es">
<head>
{%metas%}
<title>{%title%}</title>
{%favicon%}
{%css%}
<script>try{document.documentElement.setAttribute('data-theme', localStorage.getItem('tc-theme') || 'light');}catch(e){}</script>
<script>
try {
  if (localStorage.getItem('tc-detail') === '1') {
    document.documentElement.setAttribute('data-persist', 'on');
    document.documentElement.setAttribute('data-detail', 'on');
  }
} catch(e) {}
</script>
</head>
<body>
{%app_entry%}
<footer>{%config%}{%scripts%}{%renderer%}</footer>
</body>
</html>"""


def navbar() -> html.Header:
    links = [
        dcc.Link(page["name"], href=page["relative_path"],
                 id={"type": "nav-link", "path": page["relative_path"]}, className="nav-link")
        for page in sorted(dash.page_registry.values(), key=lambda p: p["order"])
    ]
    return html.Header(className="navbar", children=[
        dcc.Link("Red de monitoreo", href="/", className="brand"),
        html.Nav(links, className="nav-links"),
        html.Div(className="nav-right", children=[
            dcc.Dropdown(
                id="region-select",
                options=[{"label": r, "value": r} for r in REGIONES],
                value=DEFAULT_REGION, clearable=False, searchable=True,
                persistence=True, persistence_type="session",
            ),
            html.Span(id="stamp"),
            html.Span(data_source_label()),
            html.Button("Detalle", id="detail-toggle", className="toggle detail-toggle", n_clicks=0, type="button"),
            html.Button("Modo oscuro", id="theme-toggle", className="toggle", n_clicks=0, type="button"),
        ]),
    ])


def create_layout() -> html.Div:
    return html.Div(className="app", children=[
        dcc.Interval(id="refresh", interval=60_000, n_intervals=0),
        # Los datos se anclan a la hora en punto: los callbacks escuchan esta clave (cambia 1 vez por hora)
        # y no el reloj de 60 s, que recalculaba y reenviaba todo cada minuto sin que nada hubiera cambiado.
        dcc.Store(id="data-key", storage_type="memory", data=data_key()),
        dcc.Store(id="theme", storage_type="memory"),
        dcc.Store(id="station", storage_type="session", data=DEFAULT_STATION),
        dcc.Store(id="map-focus", storage_type="memory", data={"station": DEFAULT_STATION, "seq": 1}),
        navbar(),
        html.Main(dash.page_container, className="page"),
        html.Div(id="tip-bank", style={"display": "none"}),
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


@callback(Output("data-key", "data"), Input("refresh", "n_intervals"), State("data-key", "data"))
def tick(_, current):
    key = data_key()
    return dash.no_update if key == current else key


@callback(
    Output("tip-bank", "children"),
    Input("region-select", "value"),
    Input("data-key", "data"),
)
def update_tip_bank(region, _):
    return build_bank(region or DEFAULT_REGION)


@callback(
    Output("station", "data", allow_duplicate=True),
    Output("map-focus", "data", allow_duplicate=True),
    Input("_pages_location", "search"),
    State("map-focus", "data"),
    prevent_initial_call=True,
)
def station_from_url(search, current_focus):
    if not search:
        return dash.no_update, dash.no_update
    qs = parse_qs(search.lstrip("?"))
    st = qs.get("est", [None])[0]
    if not st:
        return dash.no_update, dash.no_update
    seq = (current_focus or {}).get("seq", 0) + 1
    return st, {"station": st, "seq": seq}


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


@callback(Output("stamp", "children"), Input("data-key", "data"), Input("region-select", "value"))
def update_stamp(_, region):
    df = current_data(region or DEFAULT_REGION)
    if df.empty or "timestamp" not in df.columns:
        return "Sin datos"
    import pandas as pd
    ts = df["timestamp"].max()
    if pd.isna(ts):
        return "Sin datos"
    return f"Medición {ts:%d-%m-%Y %H:%M}"


@callback(
    Output({"type": "nav-link", "path": ALL}, "className"),
    Input("_pages_location", "pathname"),
)
def highlight_active_link(pathname):
    paths = [o["id"]["path"] for o in ctx.outputs_list]
    return ["nav-link active" if p == (pathname or "/") else "nav-link" for p in paths]


from dash import MATCH

clientside_callback(
    """
    function(n, cls) {
        if (!n) return [window.dash_clientside.no_update, window.dash_clientside.no_update];
        const isExp = !(cls || '').includes('is-expanded');
        const nextCls = isExp ? (cls + ' is-expanded').trim() : cls.replace('is-expanded', '').trim();
        return [nextCls, isExp ? '✕' : '⤢'];
    }
    """,
    Output({"type": "panel-box", "id": MATCH}, "className"),
    Output({"type": "expand-btn", "id": MATCH}, "children"),
    Input({"type": "expand-btn", "id": MATCH}, "n_clicks"),
    State({"type": "panel-box", "id": MATCH}, "className"),
    prevent_initial_call=True,
)
from urllib.parse import parse_qs

import dash
from dash import (
    ALL,
    MATCH,
    Input,
    Output,
    State,
    callback,
    clientside_callback,
    ctx,
    dcc,
    html,
    no_update,
)

from src.datos.series import (
    DEFAULT_REGION,
    DEFAULT_STATION,
    REGIONES,
    current_data,
    data_key,
    data_source_label,
    default_station_for,
    latest_rows,
)
from src.ui import modo
from src.ui.tips import build_bank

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


def _rutas_principales():
    """Inicio no va en la barra: se llega desde la marca."""
    paginas = sorted(dash.page_registry.values(), key=lambda p: p["order"])
    paths_existentes = {p["relative_path"] for p in paginas}
    filtradas = []
    for p in paginas:
        rp = p["relative_path"]
        if rp == "/" and "/hoy" in paths_existentes:
            continue
        filtradas.append(p)
    return filtradas


def navbar() -> html.Header:
    links = [
        dcc.Link(
            page["name"],
            href=page["relative_path"],
            id={"type": "nav-link", "path": page["relative_path"]},
            className="nav-link",
        )
        for page in _rutas_principales()
    ]
    return html.Header(className="navbar", children=[
        html.Div(className="nav-left", children=[
            dcc.Link("Red de monitoreo", href="/", className="brand"),
            html.Nav(links, className="nav-links", **{"aria-label": "Navegación principal"}),
        ]),
        html.Div(className="nav-right", children=[
            dcc.Dropdown(
                id="region-select",
                options=[{"label": r, "value": r} for r in REGIONES],
                value=DEFAULT_REGION,
                clearable=False,
                searchable=True,
                persistence=True,
                persistence_type="session",
                className="nav-region-dd",
            ),
            html.Button("!", id="detail-toggle", className="detail-toggle", n_clicks=0, type="button",
                        title="Mostrar u ocultar el detalle técnico"),
            html.Button(
                "☾",
                id="theme-toggle",
                className="toggle theme-icon-btn",
                n_clicks=0,
                type="button",
                title="Cambiar entre modo claro y oscuro",
                **{"aria-label": "Cambiar tema claro u oscuro"},
            ),
        ]),
    ])


def create_layout() -> html.Div:
    return html.Div(id="app-shell", className="app", children=[
        dcc.Interval(id="refresh", interval=60_000, n_intervals=0),
        dcc.Store(id="data-key", storage_type="memory", data=data_key()),
        dcc.Store(id="theme", storage_type="memory"),
        dcc.Store(id="meta-stamp", storage_type="memory", data=""),
        dcc.Store(id="station", storage_type="session", data=DEFAULT_STATION),
        dcc.Store(id="map-focus", storage_type="memory", data={"station": DEFAULT_STATION, "seq": 1}),
        dcc.Store(id="modo", storage_type="session", data=modo.DEFECTO),
        html.Div(id="modo-flag", className="modo-flag"),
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
        return [t, t === 'dark' ? '☀' : '☾'];
    }
    """,
    Output("theme", "data"),
    Output("theme-toggle", "children"),
    Input("theme-toggle", "n_clicks"),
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


@callback(Output("meta-stamp", "data"), Input("data-key", "data"), Input("region-select", "value"))
def update_meta_stamp(_, region):
    df = current_data(region or DEFAULT_REGION)
    if df is None or df.empty or "timestamp" not in df.columns:
        return data_source_label()
    return f"Medición {latest_rows(df)['timestamp'].max():%d-%m-%Y %H:%M} · {data_source_label()}"


def seleccionar(click, actual: str | None, foco: dict | None):
    """Repetir la estación actual sube seq para recentrar el mapa."""
    trig = ctx.triggered_id
    if isinstance(trig, dict):
        elegida = trig["name"] if ctx.triggered[0]["value"] else None
    else:
        elegida = (click or {}).get("points", [{}])[0].get("customdata")
    if not elegida:
        return no_update, no_update
    if elegida == actual:
        return elegida, {"station": elegida, "seq": (foco or {}).get("seq", 0) + 1}
    return elegida, no_update


@callback(
    Output({"type": "nav-link", "path": ALL}, "className"),
    Input("_pages_location", "pathname"),
)
def highlight_active_link(pathname):
    actual = pathname or "/"
    paths = [o["id"]["path"] for o in ctx.outputs_list]
    return ["nav-link active" if p == actual else "nav-link" for p in paths]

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

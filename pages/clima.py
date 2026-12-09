"""Clima: mapa regional por comuna (con estación o modelada por IDW), viento real y estadísticos de la seleccionada."""
from __future__ import annotations

import dash
import plotly.graph_objects as go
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
    no_update,
)

from src.datos.series import (
    CLIMA_ROWS,
    DEFAULT_REGION,
    ENT,
    ENTS,
    REAL,
    # current_country,  # PAIS-OFF
    current_data,
    current_wind,
    default_station_for,
    latest_rows,
    rain_24h,
)
from src.ui.components import (
    GRAPH_CONFIG,
    clima_series,
    clima_stats,
    fill,
    map_figure,
    num,
    panel,
    station_table,
)
from src.ui.mascota import comp_mascota_reactiva

dash.register_page(__name__, path="/clima", name="Clima", title="Red de monitoreo · Clima", order=2)

EMPTY = html.P("Sin datos para esta región.", className="empty")

MAP_HELP = (
    "Cada punto es una estación de monitoreo SINCA (solo las que miden PM2,5). Como SINCA no publica meteorología en "
    "este endpoint, temperatura, humedad, viento, presión y lluvia son del modelo Open-Meteo en la ubicación de la estación "
    "(no son sensores de la estación). Las flechas son viento de Open-Meteo (modelo global de 9 a 25 km, una flecha por "
    "celda de ~22 km); si no hay conexión no se dibujan. Al expandir el panel aparecen las estadísticas y la serie de las "
    "últimas horas."
) if REAL else ("Cada punto es una comuna: los más grandes tienen estación (serie simulada del CSV) y los chicos se estiman "
            "por IDW desde las estaciones de la región. El color es la temperatura (simulada) de cada comuna. Las flechas "
            "son viento real de Open-Meteo (modelo global de 9 a 25 km, una flecha por celda de ~22 km), independiente de "
            "los datos simulados; si no hay conexión no se dibujan. Al expandir el panel aparecen las estadísticas y la "
            "serie de las últimas horas.")


def _overlay_legend(region_label: str, wind=None) -> html.Div:
    return html.Div([
        html.P("Escala", className="overlay-title"),
        html.Div(className="legend-gradient"),
        html.Div([
            html.Span("0 °C"), html.Span("35 °C"),
        ], className="legend-labels"),
        # la nota solo aparece si de verdad llegó viento (sin red o con TC_WIND=off no hay flechas)
        html.P(f"Flechas: viento real de Open-Meteo, {str(wind['time_utc'].iloc[0]).replace('T', ' ')} UTC "
               "(largo ∝ velocidad)", className="overlay-note") if wind is not None and not wind.empty else None,
        html.P(region_label, className="overlay-note"),
    ])


layout = html.Div(
    id="cli-root",
    className="bl us-page",
    **{"data-theme": "light"},
    children=[
        # dcc.Store(id="clima-level", data="region"),  # PAIS-OFF
        html.Header([
            html.Div([
                html.P(id="cli-kicker", children="Red de monitoreo · Meteorología", className="bl-kicker"),
                html.H1("Clima país", className="bl-brand"),
            ]),
            html.Div(
                id="cli-mascot-wrap",
                children=comp_mascota_reactiva(
                    condicion="Bueno",
                    frase_personalizada="Selecciona una estación para revisar lluvia, viento y temperatura.",
                ),
            ),
        ], className="bl-top"),
        html.Div(className="view split", children=[
            html.Div(className="col", children=[
                panel(
                    f"Mapa de {ENTS.lower()}",
                    [
                        fill("clima-map"),
                        html.Div([
                            html.Div([
                                html.P("Últimas 24 h", className="overlay-title"),
                                html.Div(id="map-overlay-stats"),
                            ], className="map-overlay map-overlay-bl"),
                            html.Div([
                                html.P("Últimas 48 h", className="overlay-title"),
                                dcc.Graph(id="map-overlay-series", config=GRAPH_CONFIG,
                                          style={"height": "170px"}),
                            ], className="map-overlay map-overlay-br"),
                        ], className="map-overlay-layer"),
                    ],
                    sub="Color: temperatura (Open-Meteo). Flechas: viento (Open-Meteo)" if REAL
                    else "Color: temperatura simulada. Flechas: viento real (Open-Meteo)",
                    help_text=MAP_HELP,
                    # PAIS-OFF: botones de nivel
                    # actions=[
                    #     html.Button("País", id="clima-level-country", className="seg", n_clicks=0, type="button"),
                    #     html.Button("Región", id="clima-level-region", className="seg on", n_clicks=0, type="button"),
                    # ],
                    cls="grow",
                ),
                panel(
                    f"{ENTS} de la red",
                    html.Div(id="clima-network", className="net-body"),
                    sub="Última medición, ordenada por temperatura",
                ),
            ]),
            html.Div(className="col col-detail", children=[
                html.Div(id="clima-head", className="station-head us-section"),
                panel(
                    "Estadísticos de 24 h",
                    [
                        html.Div(id="clima-stats", className="compact-stats-wrap"),
                        html.Details(
                            [
                                html.Summary("Cómo se calcula"),
                                html.P(id="clima-notes", className="notes bl-note"),
                            ],
                            className="more us-disclosure",
                            style={"marginTop": "10px"},
                        ),
                    ],
                ),
                panel(
                    "Últimas 48 h",
                    fill("clima-series"),
                    sub=f"Línea sólida: {ENT.lower()} seleccionada. Punteada: promedio de la red",
                    cls="grow",
                ),
            ]),
        ]),
    ],
)


# PAIS-OFF: nivel País desactivado (era lento: 346 comunas, mapa de 1,8 MB). Para reactivarlo, descomentar
# este callback, el Store y los botones del panel, y la rama `level` de update_clima.
# @callback(
#     Output("clima-level", "data"),
#     Output("clima-level-country", "className"),
#     Output("clima-level-region", "className"),
#     Output("map-focus", "data", allow_duplicate=True),
#     Input("clima-level-country", "n_clicks"),
#     Input("clima-level-region", "n_clicks"),
#     State("map-focus", "data"),
#     prevent_initial_call="initial_duplicate",
# )
# def switch_level(n_country, n_region, current_focus):
#     # En la carga inicial Dash también reporta un "trigger"; solo cuenta como clic si n_clicks > 0.
#     clicked = ctx.triggered_id if (n_country or n_region) else None
#     level = "country" if clicked == "clima-level-country" else "region"
#     classes = ("seg on" if level == "country" else "seg", "seg on" if level == "region" else "seg")
#     if clicked is None:  # carga inicial: nivel Región y sin tocar el foco (lo usan los enlaces ?est=)
#         return level, *classes, no_update
#     # Al cambiar de nivel se suelta el foco en la comuna: si no, el mapa se re-centra en ella (zoom 8.2) en cada
#     # render y "País" nunca muestra el país. Un seq nuevo además reinicia la cámara (uirevision).
#     seq = (current_focus or {}).get("seq", 0) + 1
#     return level, *classes, {"station": None, "seq": seq}


def _coord(v: float) -> str:
    return num(v, 4)


def _compact_stats(series) -> html.Div:
    from src.dominio.stats import summarize
    keys = [("temp", "Temp", "°C", 1), ("humedad", "Hum", "%", 0),
            ("viento", "Viento", "km/h", 1), ("precip", "Lluvia", "mm", 1)]
    rows = []
    for k, label, unit, d in keys:
        s = summarize(series[k])
        rows.append(html.Tr([
            html.Td(label, className="ov-label"),
            html.Td(f"{s['mean']:.{d}f}", className="ov-num"),
            html.Td(f"{s['min']:.{d}f}", className="ov-num"),
            html.Td(f"{s['max']:.{d}f}", className="ov-num"),
        ]))
    return html.Table([
        html.Thead(html.Tr([
            html.Th(""), html.Th("media", className="ov-num"),
            html.Th("mín", className="ov-num"), html.Th("máx", className="ov-num"),
        ])),
        html.Tbody(rows),
    ], className="overlay-table")


def _mini_series(df, station, theme):
    from src.ui.components import line_figure
    st = df[df["estacion"] == station]
    if st.empty:
        return None
    return line_figure(st["timestamp"], st["temp"], theme, unit="°C")


clientside_callback(
    """
    function(currentTheme) {
        const theme = (currentTheme === 'dark' || currentTheme === 'light') ? currentTheme : 'light';
        document.documentElement.setAttribute('data-theme', theme);
        return theme;
    }
    """,
    Output("cli-root", "data-theme", allow_duplicate=True),
    Input("theme", "data"),
    prevent_initial_call="initial_duplicate",
)


@callback(
    Output("cli-kicker", "children"),
    Input("meta-stamp", "data"),
)
def _actualizar_kicker_clima(stamp):
    return f"Meteorología · {stamp}" if stamp else "Red de monitoreo · Meteorología"


@callback(
    Output("clima-head", "children"),
    Output("clima-stats", "children"),
    Output("clima-notes", "children"),
    Output("clima-map", "figure"),
    Output("clima-series", "figure"),
    Output("clima-network", "children"),
    Output("cli-mascot-wrap", "children"),
    Output("map-overlay-stats", "children"),
    Output("map-overlay-series", "figure"),
    Input("data-key", "data"),
    Input("station", "data"),
    Input("region-select", "value"),
    Input("map-focus", "data"),
    Input("theme", "data"),
    State("clima-map", "relayoutData"),
)
def update_clima(_, station, region, focus, theme, relayout):
    region = region or DEFAULT_REGION
    df = current_data(region)
    if df is None or df.empty:
        mascot_vacio = comp_mascota_reactiva(
            condicion="Regular",
            frase_personalizada="Sin mediciones disponibles en esta región.",
        )
        return [EMPTY], "", "", {}, {}, "", mascot_vacio, "", go.Figure()

    # PAIS-OFF: al cambiar de nivel se descartaba la cámara del mapa y se usaba current_country()
    # if "clima-level.data" in ctx.triggered_prop_ids:
    #     relayout = None
    # df = current_country() if level == "country" else current_data(region)
    station = station or default_station_for(region)
    series = df[df["estacion"] == station]
    if series.empty:
        station = default_station_for(region)
        series = df[df["estacion"] == station]

    latest = latest_rows(df)
    row = series.iloc[-1]
    rain = rain_24h(df)
    wet = int((series["precip"].iloc[-24:] > 0).sum())
    lluvia_mm = float(rain[station])
    temp_actual = float(row["temp"])
    viento_ms = float(row["viento"]) / 3.6
    humedad_actual = float(row["humedad"])

    if lluvia_mm >= 1.0 or wet >= 2:
        prob_lluvia_est = 80.0
        frase = f"{station}: {lluvia_mm:.1f} mm en 24 h ({temp_actual:.1f} °C); la lluvia limpia el aire."
    elif temp_actual >= 29.0:
        prob_lluvia_est = 0.0
        frase = f"{station} a {temp_actual:.1f} °C: hidrátate y evita el sol directo al entrenar."
    else:
        prob_lluvia_est = 0.0
        frase = f"{station}: {temp_actual:.1f} °C · HR {humedad_actual:.0f} % · Viento {row['viento']:.0f} km/h."

    mascot = comp_mascota_reactiva(
        condicion="Bueno",
        prob_lluvia=prob_lluvia_est,
        humedad=humedad_actual,
        viento_ms=viento_ms,
        frase_personalizada=frase,
    )

    head = [
        html.Div([
            html.P(f"{ENT} seleccionada", className="bl-kicker"),
            html.H2(station, className="us-section-title", style={"fontSize": "1.35rem"}),
            html.P(
                f"{_coord(row['lat'])}, {_coord(row['lon'])} · {row['timestamp']:%d-%m-%Y %H:%M} · Vista {region}",
                className="us-section-meta",
            ),
        ])
    ]
    notes = ("Ventana de 24 h. Δ en presión es 3 h (mejor indicador de tormenta); "
             "en el resto, 1 h. Tend. 6 h* es la pendiente de las últimas 6 h: en ciclos "
             "diarios refleja el sol, no una anomalía; no es una predicción. "
             "Precipitación se muestra como acumulado, horas con lluvia e intensidad máxima. "
             f"Acumulado de esta {ENT.lower()} en 24 h: {lluvia_mm:.1f} mm ({wet} h con lluvia).")

    ordered = latest.sort_values("temp", ascending=False)
    records = [(r["estacion"], [r["estacion"], num(r["temp"]), num(r["humedad"], 0),
                                num(r["viento"]), num(r["presion"]), num(rain.get(r["estacion"], 0))])
               for _, r in ordered.iterrows()]
    cols = ["temp", "humedad", "viento", "presion"]
    mean = latest[cols].mean()
    std = latest[cols].std(ddof=1)
    foot = [["Media (todas)", num(mean["temp"]), num(mean["humedad"], 0), num(mean["viento"]),
             num(mean["presion"]), num(rain.mean())],
            ["Desv. est. (todas)", num(std["temp"]), num(std["humedad"], 0), num(std["viento"]),
             num(std["presion"]), num(rain.std(ddof=1))]]
    network = station_table([ENT, "Temp. °C", "Hum. %", "Viento km/h", "Presión hPa", "Lluvia 24 h mm"],
                            records, station, foot, "clima")

    # Viento real (Open-Meteo): bajo demanda, 1 petición por región y hora; None si no hay red o TC_WIND=off
    wind = current_wind(region)
    fig_map = map_figure(latest, theme, station, "clima", focus, relayout, show_labels=True, wind=wind)

    overlay_stats = _compact_stats(series)
    overlay_series = _mini_series(df, station, theme) or go.Figure()

    return (head, clima_stats(series, CLIMA_ROWS), notes,
            fig_map, clima_series(df, station, theme), network,
            mascot, overlay_stats, overlay_series)


@callback(
    Output("station", "data", allow_duplicate=True),
    Output("map-focus", "data", allow_duplicate=True),
    Input("clima-map", "clickData"),
    State("station", "data"),
    State("map-focus", "data"),
    prevent_initial_call=True,
)
def select_station_map(click, current_station, current_focus):
    if not click:
        return no_update, no_update
    picked = click["points"][0].get("customdata", no_update)
    if picked is no_update:
        return no_update, no_update
    if picked == current_station:
        seq = (current_focus or {}).get("seq", 0) + 1
        return picked, {"station": picked, "seq": seq}
    return picked, no_update


@callback(
    Output("station", "data", allow_duplicate=True),
    Output("map-focus", "data", allow_duplicate=True),
    Input({"type": "st-row", "page": "clima", "name": ALL}, "n_clicks"),
    State("station", "data"),
    State("map-focus", "data"),
    prevent_initial_call=True,
)
def select_station_table(_rows, current_station, current_focus):
    trig = ctx.triggered_id
    if not isinstance(trig, dict) or not ctx.triggered[0]["value"]:
        return no_update, no_update
    picked = trig["name"]
    if picked == current_station:
        seq = (current_focus or {}).get("seq", 0) + 1
        return picked, {"station": picked, "seq": seq}
    return picked, no_update

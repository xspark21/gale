"""Clima: mapa de estaciones y estadísticos de la estación seleccionada."""
from __future__ import annotations

import dash
from dash import ALL, Input, Output, State, callback, clientside_callback, ctx, html, no_update

from src.components import (
    clima_series,
    clima_stats,
    fill,
    map_figure,
    num,
    panel,
    station_table,
)
from src.data import (
    CLIMA_ROWS,
    DEFAULT_REGION,
    current_data,
    default_station_for,
    latest_rows,
    rain_24h,
)
from src.mascota import comp_mascota_reactiva

dash.register_page(__name__, path="/clima", name="Clima", title="Red de monitoreo · Clima", order=2)

EMPTY = html.P("Sin datos para esta región.", className="empty")

layout = html.Div(
    id="cli-root",
    className="bl us-page",
    **{"data-theme": "light"},
    children=[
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
                panel("Mapa de estaciones", fill("clima-map"), sub="Etiqueta: temperatura actual", cls="grow"),
                panel(
                    "Red de estaciones",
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
                    sub="Línea sólida: estación. Punteada: promedio de la red",
                    cls="grow",
                ),
            ]),
        ]),
    ],
)


def _coord(v: float) -> str:
    return num(v, 4)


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
    Input("refresh", "n_intervals"),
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
        return [EMPTY], "", "", {}, {}, "", mascot_vacio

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
            html.P("Estación seleccionada", className="bl-kicker"),
            html.H2(station, className="us-section-title", style={"fontSize": "1.35rem"}),
            html.P(
                f"{_coord(row['lat'])}, {_coord(row['lon'])} · {row['timestamp']:%d-%m-%Y %H:%M}",
                className="us-section-meta",
            ),
        ])
    ]
    notes = (
        f"Mín., máx., media, mediana y desviación estándar (DE) de las últimas 24 h. Tend. 6 h es la pendiente por "
        f"hora de la recta ajustada a las últimas 6 h. Precipitación acumulada en 24 h: "
        f"{lluvia_mm:.1f} mm ({wet} h con lluvia)."
    )

    ordered = latest.sort_values("temp", ascending=False)
    records = [
        (
            r["estacion"],
            [
                r["estacion"],
                num(r["temp"]),
                num(r["humedad"], 0),
                num(r["viento"]),
                num(r["presion"]),
                num(rain[r["estacion"]]),
            ],
        )
        for _, r in ordered.iterrows()
    ]
    cols = ["temp", "humedad", "viento", "presion"]
    mean = latest[cols].mean()
    std = latest[cols].std(ddof=1)
    foot = [
        [
            "Media",
            num(mean["temp"]),
            num(mean["humedad"], 0),
            num(mean["viento"]),
            num(mean["presion"]),
            num(rain.mean()),
        ],
        [
            "DE",
            num(std["temp"]),
            num(std["humedad"], 0),
            num(std["viento"]),
            num(std["presion"]),
            num(rain.std(ddof=1)),
        ],
    ]
    network = station_table(
        ["Estación", "Temp. °C", "Hum. %", "Viento", "Presión", "Lluvia 24h"],
        records,
        station,
        foot,
        "clima",
    )
    return (
        head,
        clima_stats(series, CLIMA_ROWS),
        notes,
        map_figure(latest, theme, station, "clima", focus, relayout),
        clima_series(df, station, theme),
        network,
        mascot,
    )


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
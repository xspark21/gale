"""Clima: mapa de estaciones y estadísticos de la estación seleccionada."""
import dash
from dash import ALL, Input, Output, State, callback, ctx, html, no_update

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

dash.register_page(__name__, path="/clima", name="Clima", title="Red de monitoreo · Clima", order=1)

layout = html.Div(className="view split", children=[
    html.Div(className="col", children=[
        panel("Mapa de estaciones", fill("clima-map"), sub="Etiqueta: temperatura actual", cls="grow"),
        panel("Red de estaciones", html.Div(id="clima-network", className="net-body"),
              sub="Última medición, ordenada por temperatura"),
    ]),
    html.Div(className="col col-detail", children=[
        html.Div(id="clima-head", className="station-head"),
        panel("Estadísticos de 24 h", [html.Div(id="clima-stats"), html.P(id="clima-notes", className="notes")]),
        panel("Últimas 48 h", fill("clima-series"), sub="Línea sólida: estación. Punteada: promedio de la red",
              cls="grow"),
    ]),
])


def _coord(v: float) -> str:
    return num(v, 4)


@callback(
    Output("clima-head", "children"), Output("clima-stats", "children"), Output("clima-notes", "children"),
    Output("clima-map", "figure"), Output("clima-series", "figure"), Output("clima-network", "children"),
    Input("refresh", "n_intervals"), Input("station", "data"), Input("region-select", "value"),
    Input("map-focus", "data"), Input("theme", "data"),
    State("clima-map", "relayoutData")
)


def update_clima(_, station, region, focus, theme, view, relayout):
    region = region or DEFAULT_REGION
    df = current_data(region)
    station = station or default_station_for(region)
    series = df[df["estacion"] == station]
    if series.empty:
        station = default_station_for(region)
        series = df[df["estacion"] == station]
    latest = latest_rows(df)
    row = series.iloc[-1]
    rain = rain_24h(df)
    wet = int((series["precip"].iloc[-24:] > 0).sum())

    head = [html.Div([html.H1(station, className="station-name"),
                      html.P(f"{_coord(row['lat'])}, {_coord(row['lon'])}. Medición {row['timestamp']:%d-%m-%Y %H:%M}.",
                             className="station-meta")])]
    notes = (f"Mín., máx., media, mediana y desviación estándar de las últimas 24 h. Tend. 6 h es la pendiente por "
             f"hora de una recta ajustada a las últimas 6 h. Precipitación acumulada en 24 h: "
             f"{rain[station]:.1f} mm, en {wet} h con lluvia.")

    ordered = latest.sort_values("temp", ascending=False)
    records = [(r["estacion"], [r["estacion"], num(r["temp"]), num(r["humedad"], 0), num(r["viento"]),
                                num(r["presion"]), num(rain[r["estacion"]])]) for _, r in ordered.iterrows()]
    cols = ["temp", "humedad", "viento", "presion"]
    mean = latest[cols].mean()
    std = latest[cols].std(ddof=1)
    foot = [["Media", num(mean["temp"]), num(mean["humedad"], 0), num(mean["viento"]), num(mean["presion"]),
             num(rain.mean())],
            ["Desv. est.", num(std["temp"]), num(std["humedad"], 0), num(std["viento"]), num(std["presion"]),
             num(rain.std(ddof=1))]]
    network = station_table(["Estación", "Temp. °C", "Hum. %", "Viento km/h", "Presión hPa", "Lluvia 24 h mm"],
                            records, station, foot, "clima")
    return (head, clima_stats(series, CLIMA_ROWS), notes,
            map_figure(latest, theme, station, "clima", focus, relayout),
            clima_series(df, station, theme), network)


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

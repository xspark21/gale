"""Clima: mapa de estaciones y estadísticos de la estación seleccionada."""
import dash
import pandas as pd
from dash import ALL, Input, Output, callback, html

from src.components import (
    picked_station,
    clima_series, clima_stats, fill, map_figure, num, panel, station_table,
)
from src.data import CLIMA_ROWS, DEFAULT_STATION, current_data, latest_rows, rain_24h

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
    Input("refresh", "n_intervals"), Input("station", "data"), Input("theme", "data"),
)
def update_clima(_, station, theme):
    station = station or DEFAULT_STATION
    df = current_data()
    latest = latest_rows(df)
    series = df[df["estacion"] == station]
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
    return (head, clima_stats(series, CLIMA_ROWS), notes, map_figure(latest, theme, station, "clima"),
            clima_series(df, station, theme), network)


@callback(
    Output("station", "data", allow_duplicate=True),
    Input("clima-map", "clickData"), Input({"type": "st-row", "page": "clima", "name": ALL}, "n_clicks"),
    prevent_initial_call=True,
)
def select_station(click, _rows):
    """Un clic en el mapa o en una fila de la tabla fija la estación (también en las demás páginas)."""
    return picked_station(click)

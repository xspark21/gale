"""Aire: mapa del ICA y estadísticos de contaminantes de la estación seleccionada."""
import dash
from dash import ALL, Input, Output, State, callback, ctx, dcc, html, no_update

from src.aqi import aqi_category
from src.components import (
    aire_series,
    aire_stats,
    fill,
    heatmap,
    map_figure,
    num,
    panel,
    picked_station,
    station_table,
)
from src.data import (
    ALERT_AQI,
    DEFAULT_STATION,
    current_data,
    default_station_for,
    latest_rows,
)

dash.register_page(__name__, path="/aire", name="Aire", title="Red de monitoreo · Aire", order=2)

layout = html.Div(className="view split", children=[
    dcc.Store(id="aire-view", data="tabla"),
    html.Div(className="col", children=[
        panel("Mapa de estaciones", fill("aire-map"), sub="Etiqueta: ICA actual", cls="grow"),
        panel("Red de estaciones", html.Div(id="aire-network", className="net-body"),
              sub="Última medición, ordenada por ICA",
              actions=[html.Button("Tabla", id="view-tabla", className="seg on", n_clicks=0, type="button"),
                       html.Button("PM2.5 48 h", id="view-calor", className="seg", n_clicks=0, type="button")]),
    ]),
    html.Div(className="col col-detail", children=[
        html.Div(id="aire-head", className="station-head"),
        panel("Estadísticos de 24 h", [html.Div(id="aire-stats"), html.P(id="aire-notes", className="notes")]),
        panel("Últimas 48 h", fill("aire-series"), sub="Línea punteada: umbrales del ICA y guía OMS", cls="grow"),
    ]),
])


@callback(
    Output("aire-view", "data"), Output("view-tabla", "className"), Output("view-calor", "className"),
    Input("view-tabla", "n_clicks"), Input("view-calor", "n_clicks"),
)
def switch_view(*_):
    view = "calor" if ctx.triggered_id == "view-calor" else "tabla"
    return view, "seg on" if view == "tabla" else "seg", "seg on" if view == "calor" else "seg"


@callback(
    Output("aire-head", "children"), Output("aire-stats", "children"), Output("aire-notes", "children"),
    Output("aire-map", "figure"), Output("aire-series", "figure"), Output("aire-network", "children"),
    Input("refresh", "n_intervals"), Input("station", "data"), Input("region-select", "value"),
    Input("map-focus", "data"), Input("theme", "data"), Input("aire-view", "data"),
    State("aire-map", "relayoutData"),
)

def update_aire(_, station, region, focus, theme, view, relayout):
    df = current_data(region)
    station = station or default_station_for(region)
    series = df[df["estacion"] == station]
    if series.empty:
        station = default_station_for(region)
        series = df[df["estacion"] == station]
    latest = latest_rows(df)
    row = series.iloc[-1]
    cat = aqi_category(row["aqi"])

    head = [
        html.Div([html.H1(station, className="station-name"),
                  html.P(f"{cat['advice']}", className="station-meta")]),
        html.Div([html.Span(str(int(row["aqi"])), className="aqi-value"),
                  html.Span(cat["label"], className="aqi-label")], className="aqi-block"),
    ]
    ratio = row["pm25"] / row["pm10"]
    notes = (f"Guía OMS 2021 de 24 h. Mín., máx., media, mediana y P95 de las últimas 24 h. Horas sobre guía: horas de "
             f"esas 24 en que el valor superó la guía; para el ICA, sobre {ALERT_AQI}. El ICA se calcula con PM2.5 "
             f"(escala EPA). Relación PM2.5/PM10 actual: {ratio:.2f}.")

    if view == "calor":
        network = fill(figure=heatmap(df, theme))
    else:
        ordered = latest.sort_values("aqi", ascending=False)
        records = [(r["estacion"], [r["estacion"], str(int(r["aqi"])), aqi_category(r["aqi"])["label"],
                                    num(r["pm25"]), num(r["pm10"]), num(r["o3"], 0), num(r["no2"])])
                   for _, r in ordered.iterrows()]
        cols = ["aqi", "pm25", "pm10", "o3", "no2"]
        mean, std = latest[cols].mean(), latest[cols].std(ddof=1)
        foot = [["Media", num(mean["aqi"], 0), "", num(mean["pm25"]), num(mean["pm10"]), num(mean["o3"], 0),
                 num(mean["no2"])],
                ["Desv. est.", num(std["aqi"], 0), "", num(std["pm25"]), num(std["pm10"]), num(std["o3"], 0),
                 num(std["no2"])]]
        network = station_table(["Estación", "ICA", "Categoría", "PM2.5", "PM10", "O₃", "NO₂"], records, station, foot, "aire")
    return (head, aire_stats(series, ALERT_AQI), notes,
            map_figure(latest, theme, station, "aire", focus, relayout),
            aire_series(df, station, theme), network)


@callback(
    Output("station", "data", allow_duplicate=True),
    Output("map-focus", "data", allow_duplicate=True),
    Input("aire-map", "clickData"),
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
    Input({"type": "st-row", "page": "aire", "name": ALL}, "n_clicks"),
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



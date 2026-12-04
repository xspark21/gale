"""Aire: mapa de comunas con campo modelado y estaciones reales."""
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
    station_table,
)
from src.data import ALERT_AQI, current_data, default_station_for, latest_rows

dash.register_page(__name__, path="/aire", name="Aire", title="Red de monitoreo · Aire", order=2)

ICA_HELP = ("Riesgo respiratorio ahora mismo, según la escala EPA calculada con PM2.5. "
            "0–50: aire limpio, sin precaución. 51–100: aceptable, pero asmáticos y niños pueden notar síntomas. "
            "101–150: alerta para grupos sensibles, reduce esfuerzo al aire libre. "
            "151–200: toda la población debería reducir actividad al aire libre. "
            "Sobre 200: evita salir si puedes.")

MODEL_HELP = ("Cada comuna se colorea con su ICA. Los puntos son estaciones reales; el resto de comunas "
              "se estiman por IDW desde las estaciones de la región, corrigiendo por viento (dispersa) "
              "y lluvia (lava la atmósfera). La columna 'Fuente' de la tabla indica si el dato es medido o modelado.")

layout = html.Div(className="view split", children=[
    dcc.Store(id="aire-view", data="tabla"),
    html.Div(className="col", children=[
        panel("Mapa de comunas", fill("aire-map"),
              sub="Color: ICA (medido o modelado). Puntos: estaciones reales",
              help_text=MODEL_HELP,
              cls="grow"),
        panel("Comunas de la red", html.Div(id="aire-network", className="net-body"),
              sub="Última medición, ordenada por ICA",
              help_text=("Ordenada de mayor a menor ICA. Las primeras filas son estaciones reales; "
                         "las siguientes, comunas modeladas por IDW. Clic en cualquier fila para ver el detalle."),
              actions=[html.Button("Tabla", id="view-tabla", className="seg on", n_clicks=0, type="button"),
                       html.Button("PM2.5 48 h", id="view-calor", className="seg", n_clicks=0, type="button")]),
    ]),
    html.Div(className="col col-detail", children=[
        html.Div(id="aire-head", className="station-head"),
        panel("Estadísticos de 24 h",
              [html.Div(id="aire-stats"), html.P(id="aire-notes", className="notes")],
              help_text=("Cada fila compara un contaminante con su guía OMS. '% de la guía' sobre 100 "
                         "indica que ya se superó el nivel recomendado. Shift + cursor sobre cualquier "
                         "columna para interpretar qué mide y cómo leerla.")),
        panel("Últimas 48 h", fill("aire-series"),
              sub="Línea punteada: umbrales del ICA y guía OMS",
              help_text=("Panel superior: ICA por hora (líneas en 50 y 100). Los siguientes: cada contaminante "
                         "con su guía OMS punteada. Si la curva cruza la guía y se mantiene, hubo exposición "
                         "continua, no un pico aislado."),
              cls="grow"),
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
    measured = bool(row["has_station"])

    if measured:
        head = [
            html.Div([html.H1(station, className="station-name"),
                      html.P(f"{cat['advice']}", className="station-meta")]),
            html.Div([html.Span(str(int(row["aqi"])), className="aqi-value", **{"data-help": ICA_HELP}),
                      html.Span(cat["label"], className="aqi-label", **{"data-help": ICA_HELP})],
                     className="aqi-block"),
        ]
    else:
        head = [
            html.Div([
                html.H1(station, className="station-name"),
                html.P(f"{cat['advice']} · Valor modelado por IDW desde {row['nearest_station']} "
                       f"({row['nearest_km']:.1f} km).", className="station-meta"),
            ]),
            html.Div([html.Span(str(int(row["aqi"])), className="aqi-value", **{"data-help": ICA_HELP}),
                      html.Span(cat["label"], className="aqi-label", **{"data-help": ICA_HELP})],
                     className="aqi-block"),
        ]

    ratio = row["pm25"] / row["pm10"]
    src = "medido en estación" if measured else f"modelado por IDW desde {row['nearest_station']}"
    notes = (f"Ventana de 24 h. Media y P95 responden preguntas distintas: la media dice la exposición "
             f"típica, el P95 el peor nivel que se repite. Horas sobre guía cuenta las últimas 24 h sobre "
             f"el umbral; para el ICA, sobre {ALERT_AQI}. El ICA se calcula con PM2.5 (escala EPA). "
             f"Dato {src}. Relación PM2.5/PM10 actual: {ratio:.2f}.")

    if view == "calor":
        network = fill(figure=heatmap(df, theme))
    else:
        ordered = latest.sort_values(["has_station", "aqi"], ascending=[False, False])
        records = []
        for _, r in ordered.iterrows():
            src_col = "Medido" if r["has_station"] else f"Modelado ({r['nearest_km']:.0f} km)"
            records.append((r["estacion"], [
                r["estacion"],
                str(int(r["aqi"])),
                aqi_category(r["aqi"])["label"],
                num(r["pm25"]), num(r["pm10"]), num(r["o3"], 0), num(r["no2"]),
                src_col,
            ]))
        cols = ["aqi", "pm25", "pm10", "o3", "no2"]
        st_only = latest[latest["has_station"]]
        if not st_only.empty:
            mean, std = st_only[cols].mean(), st_only[cols].std(ddof=1)
            foot = [
                ["Media (estaciones)", num(mean["aqi"], 0), "", num(mean["pm25"]), num(mean["pm10"]),
                 num(mean["o3"], 0), num(mean["no2"]), ""],
                ["Desv. est.", num(std["aqi"], 0), "", num(std["pm25"]), num(std["pm10"]),
                 num(std["o3"], 0), num(std["no2"]), ""],
            ]
        else:
            foot = None
        network = station_table(
            ["Comuna", "ICA", "Categoría", "PM2.5", "PM10", "O₃", "NO₂", "Fuente"],
            records, station, foot, "aire",
        )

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
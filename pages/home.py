"""Inicio: bienvenida y vista general de la red."""
from datetime import datetime

import dash
from dash import Input, Output, callback, dcc, html

from src.aqi import POLLUTANTS, aqi_category
from src.components import (
    fill,
    line_figure,
    metric,
    num,
    pairs,
    panel,
    signed,
    st_link,
    station_table,
)
from src.data import (
    ALERT_AQI,
    DEFAULT_REGION,
    current_data,
    latest_rows,
    network_hourly,
    rain_24h,
)

dash.register_page(__name__, path="/", name="Inicio", title="Red de monitoreo · Inicio", order=0)

def greeting() -> str:
    h = datetime.now().hour
    return "Buenos días" if 5 <= h < 12 else "Buenas tardes" if 12 <= h < 20 else "Buenas noches"

layout = html.Div(className="view home", children=[
    html.Div(className="intro", children=[
        html.Div([
            html.H1(id="home-title", className="home-title"),
            html.P(id="home-desc", className="home-text"),
        ]),
        html.Div([
            html.P(id="home-status", className="home-status"),
            html.P("Mantén Shift para ver el detalle técnico de los indicadores.", className="home-hint"),
        ]),
    ]),
    html.Div(id="home-metrics", className="metrics"),
    html.Div(className="modules", children=[
        panel("Clima", [fill("home-clima-fig"), html.Div(id="home-clima-pairs")],
              sub="Promedio de la red, 48 h, temperatura en °C",
              actions=dcc.Link("Abrir el mapa del clima", href="/clima", className="link"), cls="grow"),
        panel("Aire", [fill("home-aire-fig"), html.Div(id="home-aire-pairs")],
              sub="Promedio de la red, 48 h, PM2.5 en µg/m³",
              actions=dcc.Link("Abrir el control del aire", href="/aire", className="link"), cls="grow"),
    ]),
    panel("Alertas activas", html.Div(id="home-alerts"),
          sub=f"Comunas con ICA sobre {ALERT_AQI}. Datos simulados, no estaciones físicas."),
])

@callback(
    Output("home-title", "children"), Output("home-desc", "children"), Output("home-status", "children"),
    Output("home-metrics", "children"), Output("home-clima-fig", "figure"),
    Output("home-clima-pairs", "children"), Output("home-aire-fig", "figure"),
    Output("home-aire-pairs", "children"), Output("home-alerts", "children"),
    Input("data-key", "data"), Input("region-select", "value"), Input("theme", "data"),
)
def update_home(_, region, theme):
    region = region or DEFAULT_REGION
    df = current_data(region)
    latest = latest_rows(df)
    net = network_hourly(df)
    now, prev24 = net.iloc[-1], net.iloc[-25]
    rain = rain_24h(df)
    hottest, coldest = latest.loc[latest["temp"].idxmax()], latest.loc[latest["temp"].idxmin()]
    windiest, worst = latest.loc[latest["viento"].idxmax()], latest.loc[latest["aqi"].idxmax()]
    alerts = latest[latest["aqi"] > ALERT_AQI].sort_values("aqi", ascending=False)
    net_aqi = round(now["aqi"])
    cat = aqi_category(net_aqi)

    n_est = len(latest)
    desc = (f"Esta red mide el clima de superficie y la calidad del aire en {n_est} comunas de {region}. "
            f"Aquí está el resumen; Clima y Aire muestran el detalle por comuna. "
            f"Las comunas son simuladas; no corresponden a estaciones físicas de monitoreo.")
    n_st = int(latest["has_station"].sum())
    status = (f"{n_est} comunas: {n_st} con estación y {n_est - n_st} modeladas por IDW. "
              f"Última medición {latest['timestamp'].max():%d-%m-%Y %H:%M}.")

    metrics = [
        metric("Temperatura media", f"{now['temp']:.1f} °C", f"De {coldest['temp']:.1f} a {hottest['temp']:.1f} °C entre comunas", href="/clima", tip="kpi:temp"),
        metric("Humedad media", f"{now['humedad']:.0f} %", f"{signed(now['humedad'] - prev24['humedad'], 0)} puntos desde ayer", href="/clima", tip="kpi:humedad"),
        metric("Lluvia en 24 h", f"{rain.mean():.1f} mm", f"Máximo {rain.max():.1f} mm en {rain.idxmax()}", href="/clima", tip="kpi:lluvia"),
        metric("ICA medio", str(net_aqi), f"{cat['label']}, {signed(now['aqi'] - prev24['aqi'], 0)} desde ayer", href="/aire", tip="kpi:aqi"),
        metric("Comunas en alerta", f"{len(alerts)} de {n_est}", f"Mayor ICA: {worst['estacion']}, {int(worst['aqi'])}", href="/aire", tip="kpi:alertas"),
    ]

    clima_pairs = pairs([
        ("Temperatura media, 48 h", f"{net['temp'].mean():.1f} °C"),
        ("Comuna más cálida", st_link("clima", hottest["estacion"], f"{hottest['estacion']}, {hottest['temp']:.1f} °C")),
        ("Comuna más fría", st_link("clima", coldest["estacion"], f"{coldest['estacion']}, {coldest['temp']:.1f} °C")),
        ("Viento máximo", f"{windiest['viento']:.0f} km/h en {windiest['estacion']}"),
    ])
    guide = POLLUTANTS["pm25"][1]
    counts = latest["aqi"].map(lambda a: aqi_category(a)["label"]).value_counts()
    aire_pairs = pairs([
        ("PM2.5 medio, ahora", f"{now['pm25']:.1f} µg/m³ ({now['pm25'] / guide:.1f} veces la guía OMS)"),
        ("Comuna con mayor ICA", st_link("aire", worst["estacion"], f"{worst['estacion']}, {int(worst['aqi'])}")),
        ("Comunas por categoría", ", ".join(f"{k} {v}" for k, v in counts.items())),
        ("Categoría del ICA medio", cat["label"]),
    ])

    if alerts.empty:
        alert_view = html.P("Sin alertas: todas las comunas están bajo el umbral.", className="notes")
    else:
        records = []
        for _, r in alerts.head(4).iterrows():
            records.append((r["estacion"], [r["estacion"], str(int(r["aqi"])), aqi_category(r["aqi"])["label"], num(r["pm25"]), num(r["pm10"])]))
        alert_view = station_table(["Estación", "ICA", "Categoría", "PM2.5 µg/m³", "PM10 µg/m³"], records, None, page="aire", tip_mode=True, link_page="aire")

    return (greeting(), desc, status, metrics,
            line_figure(net["timestamp"], net["temp"], theme, unit="°C"), clima_pairs,
            line_figure(net["timestamp"], net["pm25"], theme, guide=guide, unit="µg/m³"),
            aire_pairs, alert_view)
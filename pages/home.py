"""Inicio: bienvenida y vista general de la red."""
from datetime import datetime

import dash
from dash import Input, Output, callback, dcc, html

from src.aqi import POLLUTANTS, aqi_category
from src.components import fill, line_figure, metric, num, pairs, panel, signed, table
from src.data import (
    ALERT_AQI, DEFAULT_REGION, current_data, latest_rows, network_hourly, rain_24h,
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
        html.P(id="home-status", className="home-status"),
    ]),
    html.Div(id="home-metrics", className="metrics"),
    html.Div(className="modules", children=[
        panel("Clima", [fill("home-clima-fig"), html.Div(id="home-clima-pairs")],
              sub="Promedio de la red, 48 h, temperatura en °C",
              help_text="Temperatura promedio de todas las comunas en 48 h. Sirve para ver la tendencia general de la región, no para decidir si llevar abrigo en una comuna concreta: eso lo ves en Clima.",
              actions=dcc.Link("Abrir el mapa del clima", href="/clima", className="link"), cls="grow"),
        panel("Aire", [fill("home-aire-fig"), html.Div(id="home-aire-pairs")],
              sub="Promedio de la red, 48 h, PM2.5 en µg/m³",
              help_text="PM2.5 promedio de la red. La línea punteada es la guía OMS de 24 h: si la curva la cruza, hubo exposición por encima del nivel recomendado, aunque el pico no sea alto.",
              actions=dcc.Link("Abrir el control del aire", href="/aire", className="link"), cls="grow"),
    ]),
    panel("Alertas activas", html.Div(id="home-alerts"),
          sub=f"Comunas con ICA sobre {ALERT_AQI}. Datos simulados, no estaciones físicas.",
          help_text="Solo comunas que en este momento superan ICA 100. Es un umbral operativo: por encima, los grupos sensibles ya pueden notar síntomas. No lista comunas que estuvieron en alerta antes y ya bajaron."),
])


@callback(
    Output("home-title", "children"), Output("home-desc", "children"), Output("home-status", "children"),
    Output("home-metrics", "children"), Output("home-clima-fig", "figure"),
    Output("home-clima-pairs", "children"), Output("home-aire-fig", "figure"),
    Output("home-aire-pairs", "children"), Output("home-alerts", "children"),
    Input("refresh", "n_intervals"), Input("region-select", "value"), Input("theme", "data"),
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
    status = f"{n_est} de {n_est} comunas con datos. Última medición {latest['timestamp'].max():%d-%m-%Y %H:%M}."

    metrics = [
        metric("Temperatura media", f"{now['temp']:.1f} °C",
               f"De {coldest['temp']:.1f} a {hottest['temp']:.1f} °C entre comunas",
               help_text=("Promedio regional: te dice si en general hace calor o frío, "
                          "pero no si en tu comuna es más frío o más cálido. "
                          "Para eso mira el rango de comunas que aparece abajo del número.")),
        metric("Humedad media", f"{now['humedad']:.0f} %",
               f"{signed(now['humedad'] - prev24['humedad'], 0)} puntos desde ayer",
               help_text=("Sobre 70 % se siente pegajoso, la ropa no seca y baja la visibilidad por niebla. "
                          "Bajo 30 % hay resequedad en ojos y vías respiratorias. "
                          "'Puntos desde ayer' compara con la misma hora de ayer, no con el promedio del día.")),
        metric("Lluvia en 24 h", f"{rain.mean():.1f} mm",
               f"Máximo {rain.max():.1f} mm en {rain.idxmax()}",
               help_text=("Lluvia acumulada en las últimas 24 h. Es volumen, no intensidad: "
                          "5 mm puede ser llovizna todo el día; 20 mm en una hora ya genera anegamientos. "
                          "El máximo muestra la comuna más mojada, útil si la lluvia fue localizada.")),
        metric("ICA medio", str(net_aqi),
               f"{cat['label']}, {signed(now['aqi'] - prev24['aqi'], 0)} desde ayer",
               help_text=("Resumen del riesgo respiratorio de la red. 0–50 aire limpio; 51–100 aceptable, "
                          "pero sensibles ya notan síntomas; 101–150 alerta para asmáticos, niños y adultos mayores; "
                          "sobre 150, toda la población debería reducir esfuerzo al aire libre.")),
        metric("Comunas en alerta", f"{len(alerts)} de {n_est}",
               f"Mayor ICA: {worst['estacion']}, {int(worst['aqi'])}",
               help_text=("Comunas con ICA sobre 100 en este momento. Si la tuya aparece, "
                          "evita ejercicio al aire libre y mantén ventanas cerradas hasta que baje. "
                          "Las comunas son simuladas, no estaciones físicas.")),
    ]

    clima_pairs = pairs([
        ("Temperatura media, 48 h", f"{net['temp'].mean():.1f} °C"),
        ("Comuna más cálida", f"{hottest['estacion']}, {hottest['temp']:.1f} °C"),
        ("Comuna más fría", f"{coldest['estacion']}, {coldest['temp']:.1f} °C"),
        ("Viento máximo", f"{windiest['viento']:.0f} km/h en {windiest['estacion']}"),
    ])
    guide = POLLUTANTS["pm25"][1]
    counts = latest["aqi"].map(lambda a: aqi_category(a)["label"]).value_counts()
    aire_pairs = pairs([
        ("PM2.5 medio, ahora", f"{now['pm25']:.1f} µg/m³ ({now['pm25'] / guide:.1f} veces la guía OMS)"),
        ("Comuna con mayor ICA", f"{worst['estacion']}, {int(worst['aqi'])}"),
        ("Comunas por categoría", ", ".join(f"{k} {v}" for k, v in counts.items())),
        ("Categoría del ICA medio", cat["label"]),
    ])

    if alerts.empty:
        alert_view = html.P("Sin alertas: todas las comunas están bajo el umbral.", className="notes")
    else:
        rows = [[r["estacion"], str(int(r["aqi"])), aqi_category(r["aqi"])["label"],
                 num(r["pm25"]), num(r["pm10"])] for _, r in alerts.head(4).iterrows()]
        alert_view = table(["Comuna", "ICA", "Categoría", "PM2.5 µg/m³", "PM10 µg/m³"], rows)

    return (greeting(), desc, status, metrics,
            line_figure(net["timestamp"], net["temp"], theme, unit="°C"), clima_pairs,
            line_figure(net["timestamp"], net["pm25"], theme, guide=guide, unit="µg/m³"),
            aire_pairs, alert_view)
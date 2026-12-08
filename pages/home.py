"""Inicio: bienvenida, pronóstico GEC del día y vista general de la red."""
import logging

import dash
import pandas as pd
import plotly.graph_objects as go
from dash import Input, Output, callback, dcc, html

from src import interpretacion as interp
from src.aqi import POLLUTANTS
from src.components import fill, line_figure, metric, num, pairs, panel, signed, table
from src.data import DEFAULT_REGION, current_data, latest_rows, network_hourly, rain_24h
from src.gec import CONDICIONES, ahora_local, clasificar, condiciones_24h, pronostico_hoy
from src.modo import normalizar

log = logging.getLogger("home")

dash.register_page(__name__, path="/", name="Inicio", title="Red de monitoreo · Inicio", order=0)


def greeting() -> str:
    h = ahora_local().hour  # hora de Santiago, no la del servidor
    return "Buenos días" if 5 <= h < 12 else "Buenas tardes" if 12 <= h < 20 else "Buenas noches"


layout = html.Div(className="view home", children=[
    html.Div(className="intro", children=[
        html.Div([
            html.H1(id="home-title", className="home-title"),
            html.P(id="home-desc", className="home-text"),
        ]),
        html.P(id="home-status", className="home-status"),
    ]),
    html.Div(id="home-forecast"),
    html.Div(id="home-metrics", className="metrics"),
    html.Div(className="modules", children=[
        panel("Clima", [fill("home-clima-fig"), html.Div(id="home-clima-pairs")],
              sub="Promedio de la red, últimas 48 h",
              actions=dcc.Link("Abrir el mapa del clima", href="/clima", className="link"), cls="grow"),
        panel("Aire", [fill("home-aire-fig"), html.Div(id="home-aire-pairs")],
              sub="Promedio de la red, últimas 48 h",
              actions=dcc.Link("Abrir el control del aire", href="/aire", className="link"), cls="grow"),
    ]),
    panel("Alertas activas", html.Div(id="home-alerts"), sub="Estaciones en Alerta o peor"),
])


def _msg(text, error=False):
    return html.P(text, className="empty is-error" if error else "empty")


def _empty_fig(text):
    fig = go.Figure()
    fig.update_layout(
        xaxis={"visible": False}, yaxis={"visible": False},
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        margin={"l": 0, "r": 0, "t": 0, "b": 0},
        annotations=[{"text": text, "showarrow": False, "font": {"size": 14}}],
    )
    return fig


def _forecast(fc, usual=False):
    """Franja con la condición prevista para hoy en la Región Metropolitana; enlaza con «Hoy». Vacía si no hay pronóstico."""
    if not fc:
        return ""
    demo = " · demostración" if fc["demo"] else ""
    if usual:
        titulo = f"{interp.NOMBRES[fc['cond']]} · {fc['cond']}"
        texto = f"{interp.consejo(fc['cond'])[0]} {interp.equivalencia_dia(fc['pm25'])}"
        kicker = f"Pronóstico para {fc['etiqueta'].lower()} · Región Metropolitana{demo}"
    else:
        titulo = fc["cond"]
        texto = f"{fc['frase']} MP2,5 {fc['pm25']:g} · MP10 {fc['pm10']:g} µg/m³ (24 h)."
        kicker = f"Pronóstico GEC · {fc['etiqueta']} · Región Metropolitana{demo}"
    return dcc.Link([
        html.Span(kicker, className="fc-kicker"),
        html.Span(titulo, className="fc-cond"),
        html.Span(texto, className="fc-text"),
        html.Span("Ver recomendaciones", className="fc-go"),
    ], href="/hoy", className=f"fc c-{fc['cond'].lower()}")


def _no_data(text, error=False, usual=False):
    fig = _empty_fig(text)
    return "Red de monitoreo", "", "", _forecast(pronostico_hoy(), usual), [], fig, "", fig, "", _msg(text, error)


@callback(
    Output("home-title", "children"), Output("home-desc", "children"), Output("home-status", "children"),
    Output("home-forecast", "children"),
    Output("home-metrics", "children"), Output("home-clima-fig", "figure"), Output("home-clima-pairs", "children"),
    Output("home-aire-fig", "figure"), Output("home-aire-pairs", "children"), Output("home-alerts", "children"),
    Input("refresh", "n_intervals"), Input("region-select", "value"), Input("theme", "data"), Input("modo", "data"),
)
def update_home(_, region, theme, modo):
    region = region or DEFAULT_REGION
    modo = normalizar(modo)
    try:
        return _build_home(region, theme, modo)
    except Exception:
        log.exception("update_home falló (region=%s)", region)
        return _no_data("Error al calcular los datos. Revisa la consola del servidor.", True, modo == "usual")


def _build_home(region, theme, modo="tecnico"):
    usual = modo == "usual"
    df = current_data(region)
    if df is None or df.empty:
        log.warning("current_data(%r) devolvió vacío", region)
        return _no_data("Sin datos para esta región.", usual=usual)

    df = df.dropna(subset=["temp", "pm25", "aqi"])
    latest = latest_rows(df).dropna(subset=["aqi", "temp"])
    net = network_hourly(df).dropna(subset=["temp", "pm25", "aqi"])
    gec = condiciones_24h(df)
    if latest.empty or len(net) < 2 or gec.empty:
        log.warning("Datos insuficientes: latest=%d, net=%d, gec=%d", len(latest), len(net), len(gec))
        return _no_data("Sin registros suficientes en las últimas 48 h.", usual=usual)

    now = net.iloc[-1]
    prev24 = net.iloc[-25] if len(net) >= 25 else net.iloc[0]
    rain = rain_24h(df)
    hottest, coldest = latest.loc[latest["temp"].idxmax()], latest.loc[latest["temp"].idxmin()]
    windiest = latest.loc[latest["viento"].idxmax()]
    tab = latest.merge(gec[["pm10", "pm25", "nivel", "cond"]].rename(columns={"pm10": "pm10_24", "pm25": "pm25_24"}),
                       left_on="estacion", right_index=True, how="inner").sort_values(["nivel", "pm25_24"], ascending=False)
    worst = tab.iloc[0]
    alerts = tab[tab["nivel"] >= 2]
    net_aqi = round(now["aqi"])
    net_cond = clasificar(gec["pm10"].mean(), gec["pm25"].mean())[1]

    n_est = len(latest)
    last = pd.Timestamp(latest["timestamp"].max())
    age_h = (pd.Timestamp.now(tz=last.tz) - last).total_seconds() / 3600
    guide = POLLUTANTS["pm25"][1]
    counts = tab["cond"].value_counts()
    pm25_red = gec["pm25"].mean()
    if age_h > 48:
        log.warning("Datos con %.0f h de antigüedad", age_h)

    clima_pairs = pairs([
        ("Temperatura media, 48 h", f"{net['temp'].mean():.1f} °C"),
        ("Estación más cálida", f"{hottest['estacion']}, {hottest['temp']:.1f} °C"),
        ("Estación más fría", f"{coldest['estacion']}, {coldest['temp']:.1f} °C"),
        ("Viento máximo", f"{windiest['viento']:.0f} km/h en {windiest['estacion']}"),
    ])

    if usual:
        desc = f"Así están el aire y el tiempo hoy en {region}. Más abajo tienes el detalle por comuna."
        status = f"Datos actualizados el {last:%d-%m-%Y a las %H:%M}."
        if age_h > 48:
            status += f" Atención: tienen {age_h:.0f} horas de antigüedad."
        metrics = [
            metric("Temperatura", f"{now['temp']:.0f} °C", f"Entre {coldest['temp']:.0f} y {hottest['temp']:.0f} °C según la comuna"),
            metric("Humedad", f"{now['humedad']:.0f} %", f"{signed(now['humedad'] - prev24['humedad'], 0)} puntos respecto de ayer"),
            metric("Lluvia en 24 h", f"{rain.mean():.1f} mm", f"La mayor cantidad cayó en {rain.idxmax()}"),
            metric("Aire hoy", interp.NOMBRES[net_cond], f"Nivel oficial: {net_cond}"),
            metric("Comunas en alerta", f"{len(alerts)} de {n_est}", f"La más afectada: {worst['estacion']}"),
        ]
        aire_pairs = pairs([
            ("Todo el día respirando este aire", interp.cig_corto(pm25_red)),
            ("Una hora de trote", "≈ " + interp._cig(interp.cigarrillos_trote(pm25_red))),
            ("Comuna más afectada", f"{worst['estacion']}: {interp.NOMBRES[worst['cond']].lower()}"),
            ("Comunas por nivel", ", ".join(f"{interp.NOMBRES[c].lower()} {counts[c]}" for c in CONDICIONES if c in counts)),
        ])
        if alerts.empty:
            alert_view = _msg("Buenas noticias: ninguna comuna está en alerta ahora.")
        else:
            rows = [[r["estacion"], interp.NOMBRES[r["cond"]], interp.cig_corto(r["pm25_24"])] for _, r in alerts.head(4).iterrows()]
            alert_view = table(["Comuna", "Aire hoy", "Equivale a"], rows)
    else:
        desc = (f"Esta red mide el clima de superficie y la calidad del aire en {n_est} comunas de {region}. "
                f"Aquí está el resumen. Clima y Aire muestran el detalle por estación.")
        status = f"{n_est} de {n_est} estaciones en línea. Última medición {last:%d-%m-%Y %H:%M}."
        if age_h > 48:
            status += f" Atención: datos con {age_h:.0f} h de antigüedad."
        metrics = [
            metric("Temperatura media", f"{now['temp']:.1f} °C",
                   f"De {coldest['temp']:.1f} a {hottest['temp']:.1f} °C entre estaciones"),
            metric("Humedad media", f"{now['humedad']:.0f} %", f"{signed(now['humedad'] - prev24['humedad'], 0)} puntos desde ayer"),
            metric("Lluvia en 24 h", f"{rain.mean():.1f} mm", f"Máximo {rain.max():.1f} mm en {rain.idxmax()}"),
            metric("Condición de la red", net_cond, f"ICA medio {net_aqi} ({signed(now['aqi'] - prev24['aqi'], 0)} desde ayer)"),
            metric("Estaciones en alerta", f"{len(alerts)} de {n_est}", f"Más crítica: {worst['estacion']}, {worst['cond']}"),
        ]
        aire_pairs = pairs([
            ("PM2.5 medio, ahora", f"{now['pm25']:.1f} µg/m³ ({now['pm25'] / guide:.1f} veces la guía OMS)"),
            ("Estación más crítica", f"{worst['estacion']}, {worst['cond']}"),
            ("Estaciones por condición", ", ".join(f"{c} {counts[c]}" for c in CONDICIONES if c in counts)),
            ("Condición de la red (24 h)", net_cond),
        ])
        if alerts.empty:
            alert_view = _msg("Sin alertas: ninguna estación está en Alerta o peor.")
        else:
            rows = [[r["estacion"], r["cond"], num(r["pm25_24"], 0), num(r["pm10_24"], 0), str(int(r["aqi"]))]
                    for _, r in alerts.head(4).iterrows()]
            alert_view = table(["Estación", "Condición", "MP2,5 24 h", "MP10 24 h", "ICA"], rows)

    return (greeting(), desc, status, _forecast(pronostico_hoy(), usual), metrics,
            line_figure(net["timestamp"], net["temp"], theme, unit="°C"), clima_pairs,
            line_figure(net["timestamp"], net["pm25"], theme, guide=guide, unit="µg/m³"), aire_pairs, alert_view)

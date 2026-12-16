import logging

import dash
import pandas as pd
from dash import Input, Output, callback, dcc, html

from src.datos.series import DEFAULT_REGION, current_data, latest_rows, network_hourly, rain_24h
from src.dominio import interpretacion as interp
from src.dominio.aqi import POLLUTANTS
from src.dominio.condicion import cielo_estimado, condicion_de_region
from src.dominio.gec import CONDICIONES, clasificar, condiciones_24h
from src.dominio.hora import ahora_local
from src.dominio.medidas import ACCIONES
from src.ui.boletin import CIELOS
from src.ui.components import (
    metric,
    num,
    pairs,
    panel,
    signed,
    st_link,
    station_table,
    table,
)
from src.ui.modo import normalizar

log = logging.getLogger("home")

dash.register_page(__name__, path="/", name="Inicio", title="Red de monitoreo · Inicio", order=0)


def greeting() -> str:
    h = ahora_local().hour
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
    html.Div(id="home-forecast"),
    html.Div(id="home-metrics", className="metrics"),
    html.Div(className="modules", children=[
        panel("Clima", [html.Div(id="home-clima-fig"), html.Div(id="home-clima-pairs")],
              sub="Por día: promedio de la red",
              actions=dcc.Link("Abrir el mapa del clima", href="/clima", className="link"), cls="grow"),
        panel("Aire", [html.Div(id="home-aire-fig"), html.Div(id="home-aire-pairs")],
              sub="Por día: promedio de la red",
              actions=dcc.Link("Abrir el control del aire", href="/aire", className="link"), cls="grow"),
    ]),
    panel("Alertas activas", html.Div(id="home-alerts"),
          sub="Estaciones en Alerta GEC o peor. Datos preliminares de SINCA."),
])


def _msg(text, error=False):
    return html.P(text, className="empty is-error" if error else "empty")


def _no_data(text, error=False):
    vacio = html.Div()
    return "Red de monitoreo", "", "", [], vacio, "", vacio, "", _msg(text, error)


def _condicion_hoy(region: str, usual: bool):
    try:
        dia = condicion_de_region(region)
    except ValueError:
        return ""
    cond = dia.clas.condicion
    if usual:
        titulo = f"{interp.NOMBRES[cond]} · {cond}"
        texto = f"{interp.consejo(cond)[0]} {interp.equivalencia_dia(dia.pm25)}"
    else:
        titulo = cond
        texto = f"{ACCIONES[cond][0]} MP2,5 {dia.pm25:.0f} · MP10 {dia.pm10:.0f} µg/m³ (24 h)."
    return dcc.Link([
        html.Span(f"Condición medida (24 h) · {dia.etiqueta} · {dia.estacion}", className="fc-kicker"),
        html.Span(titulo, className="fc-cond"),
        html.Span(texto, className="fc-text"),
        html.Span("Ver recomendaciones", className="fc-go"),
    ], href="/hoy", className=f"fc c-{cond.lower()}")


@callback(
    Output("home-forecast", "children"),
    Input("refresh", "n_intervals"), Input("modo", "data"), Input("region-select", "value"),
)
def update_forecast(_, modo, region):
    return _condicion_hoy(region or DEFAULT_REGION, normalizar(modo) == "usual")


@callback(
    Output("home-title", "children"), Output("home-desc", "children"), Output("home-status", "children"),
    Output("home-metrics", "children"),
    Output("home-clima-fig", "children"), Output("home-clima-pairs", "children"),
    Output("home-aire-fig", "children"), Output("home-aire-pairs", "children"),
    Output("home-alerts", "children"),
    Input("data-key", "data"), Input("region-select", "value"), Input("theme", "data"), Input("modo", "data"),
)
def update_home(_, region, theme, modo):
    region = region or DEFAULT_REGION
    modo = normalizar(modo)
    try:
        return _build_home(region, theme, modo)
    except Exception:
        log.exception("update_home falló (region=%s)", region)
        return _no_data("Error al calcular los datos. Revisa la consola del servidor.", True)


def _tarjetas_por_dia(net: pd.DataFrame, es_clima: bool, usual: bool) -> html.Div:
    dias = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
    tarjetas = []
    for fecha, g in net.groupby(net["timestamp"].dt.date):
        label = f"{dias[fecha.weekday()]} {fecha.day:02d}"
        if es_clima:
            cielo = cielo_estimado(g["humedad"].mean(), g["precip"].sum())
            tarjetas.append(html.Div([
                html.Div(label, className="fc-day"),
                html.Div(CIELOS[cielo], className="fc-icon"),
                html.Div(f"{g['temp'].max():.0f}°", className="fc-max"),
                html.Div(f"{g['temp'].min():.0f}°", className="fc-min"),
            ], className="forecast-card"))
        else:
            pm25 = g["pm25"].mean()
            cond = clasificar(g["pm10"].mean(), pm25).condicion
            tarjetas.append(html.Div([
                html.Div(label, className="fc-day"),
                html.Div(interp.NOMBRES[cond] if usual else cond, className="fc-cond-badge"),
                html.Div(f"{pm25:.0f} µg/m³", className="fc-pm25"),
            ], className=f"forecast-card c-{cond.lower()}"))
    return html.Div(tarjetas, className="forecast-grid")


def _build_home(region, theme, modo="tecnico"):
    usual = modo == "usual"
    df = current_data(region)
    if df is None or df.empty:
        log.warning("current_data(%r) devolvió vacío", region)
        return _no_data("Sin datos para esta región.")

    df = df.dropna(subset=["temp", "pm25", "aqi"])
    latest = latest_rows(df).dropna(subset=["aqi", "temp"])
    net = network_hourly(df).dropna(subset=["temp", "pm25", "aqi"])
    gec = condiciones_24h(df)
    if latest.empty or len(net) < 2 or gec.empty:
        log.warning("Datos insuficientes: latest=%d, net=%d, gec=%d", len(latest), len(net), len(gec))
        return _no_data("Sin registros suficientes en las últimas 48 h.")

    now = latest[["temp", "humedad", "pm25", "aqi"]].mean()
    prev24 = net.iloc[-25] if len(net) >= 25 else net.iloc[0]
    rain = rain_24h(df)
    hottest, coldest = latest.loc[latest["temp"].idxmax()], latest.loc[latest["temp"].idxmin()]
    windiest = latest.loc[latest["viento"].idxmax()]
    tab = latest.merge(gec[["pm10", "pm25", "nivel", "cond"]].rename(columns={"pm10": "pm10_24", "pm25": "pm25_24"}),
                       left_on="estacion", right_index=True, how="inner").sort_values(["nivel", "pm25_24"], ascending=False)
    worst = tab.iloc[0]
    alerts = tab[tab["nivel"] >= 2]
    net_aqi = round(now["aqi"])
    net_cond = clasificar(gec["pm10"].mean(), gec["pm25"].mean()).condicion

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
        ("Estación más cálida", st_link("clima", hottest["estacion"], f"{hottest['estacion']}, {hottest['temp']:.1f} °C")),
        ("Estación más fría", st_link("clima", coldest["estacion"], f"{coldest['estacion']}, {coldest['temp']:.1f} °C")),
        ("Viento máximo", f"{windiest['viento']:.0f} km/h en {windiest['estacion']}"),
    ])

    if usual:
        desc = f"Aire y tiempo de hoy en {region}. El detalle por estación está en Clima y Aire."
        status = f"Datos actualizados el {last:%d-%m-%Y a las %H:%M}."
        if age_h > 48:
            status += f" Atención: tienen {age_h:.0f} horas de antigüedad."
        metrics = [
            metric("Temperatura", f"{now['temp']:.0f} °C", f"Entre {coldest['temp']:.0f} y {hottest['temp']:.0f} °C según la estación",
                   href="/clima", tip="kpi:temp"),
            metric("Humedad", f"{now['humedad']:.0f} %", f"{signed(now['humedad'] - prev24['humedad'], 0)} puntos respecto de ayer",
                   href="/clima", tip="kpi:humedad"),
            metric("Lluvia en 24 h", f"{rain.mean():.1f} mm", f"La mayor cantidad cayó en {rain.idxmax()}",
                   href="/clima", tip="kpi:lluvia"),
            metric("Aire hoy", interp.NOMBRES[net_cond], f"Nivel oficial: {net_cond}", href="/aire", tip="kpi:aqi"),
            metric("Estaciones en alerta", f"{len(alerts)} de {n_est}", f"La más afectada: {worst['estacion']}",
                   href="/aire", tip="kpi:alertas"),
        ]
        aire_pairs = pairs([
            ("Todo el día respirando este aire", interp.cig_corto(pm25_red)),
            ("Una hora de trote", "≈ " + interp._cig(interp.cigarrillos_trote(pm25_red))),
            ("Estación más afectada", st_link("aire", worst["estacion"], f"{worst['estacion']}: {interp.NOMBRES[worst['cond']].lower()}")),
            ("Estaciones por nivel", ", ".join(f"{interp.NOMBRES[c].lower()} {counts[c]}" for c in CONDICIONES if c in counts)),
        ])
        if alerts.empty:
            alert_view = _msg("Ninguna estación está en Alerta o peor.")
        else:
            rows = [[r["estacion"], interp.NOMBRES[r["cond"]], interp.cig_corto(r["pm25_24"])] for _, r in alerts.head(4).iterrows()]
            alert_view = table(["Estación", "Aire hoy", "Equivale a"], rows)
    else:
        desc = (f"{n_est} estaciones de monitoreo SINCA en {region}. Clima y Aire muestran el detalle por estación. "
                "El material particulado es medido (preliminar, sin validar); la meteorología es del modelo Open-Meteo "
                "en la ubicación de cada estación.")
        status = f"{n_est} estaciones con MP2,5 reciente. Última medición {last:%d-%m-%Y %H:%M}."
        if age_h > 48:
            status += f" Atención: datos con {age_h:.0f} h de antigüedad."
        metrics = [
            metric("Temperatura media", f"{now['temp']:.1f} °C",
                   f"De {coldest['temp']:.1f} a {hottest['temp']:.1f} °C entre estaciones", href="/clima", tip="kpi:temp"),
            metric("Humedad media", f"{now['humedad']:.0f} %",
                   f"{signed(now['humedad'] - prev24['humedad'], 0)} puntos desde ayer", href="/clima", tip="kpi:humedad"),
            metric("Lluvia en 24 h", f"{rain.mean():.1f} mm", f"Máximo {rain.max():.1f} mm en {rain.idxmax()}",
                   href="/clima", tip="kpi:lluvia"),
            metric("Condición de la red", net_cond, f"ICA medio {net_aqi} ({signed(now['aqi'] - prev24['aqi'], 0)} desde ayer)",
                   href="/aire", tip="kpi:aqi"),
            metric("Estaciones en alerta", f"{len(alerts)} de {n_est}", f"Más crítica: {worst['estacion']}, {worst['cond']}",
                   href="/aire", tip="kpi:alertas"),
        ]
        aire_pairs = pairs([
            ("MP2,5 medio, ahora", f"{now['pm25']:.1f} µg/m³ ({now['pm25'] / guide:.1f} veces la guía OMS)"),
            ("Estación más crítica", st_link("aire", worst["estacion"], f"{worst['estacion']}, {worst['cond']}")),
            ("Estaciones por condición", ", ".join(f"{c} {counts[c]}" for c in CONDICIONES if c in counts)),
            ("Condición de la red (24 h)", net_cond),
        ])
        if alerts.empty:
            alert_view = _msg("Ninguna estación está en Alerta o peor.")
        else:
            records = [(r["estacion"], [r["estacion"], r["cond"], num(r["pm25_24"], 0), num(r["pm10_24"], 0), str(int(r["aqi"]))])
                       for _, r in alerts.head(4).iterrows()]
            alert_view = station_table(["Estación", "Condición", "MP2,5 24 h", "MP10 24 h", "ICA"], records, None,
                                       page="aire", tip_mode=True, link_page="aire")

    clima_tarjetas = _tarjetas_por_dia(net, es_clima=True, usual=usual)
    aire_tarjetas = _tarjetas_por_dia(net, es_clima=False, usual=usual)

    return (greeting(), desc, status, metrics,
            clima_tarjetas, clima_pairs,
            aire_tarjetas, aire_pairs, alert_view)

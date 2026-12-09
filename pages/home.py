"""Inicio: bienvenida, pronóstico GEC del día y vista general de la red."""
import logging

import dash
import pandas as pd
from dash import Input, Output, callback, dcc, html

from src.boletin.gec import (
    CONDICIONES,
    ahora_local,
    clasificar,
    condiciones_24h,
    pronostico_hoy,
)
from src.boletin.prototipo import hoy_local
from src.datos.series import (
    DEFAULT_REGION,
    ENT,
    ENTS,
    REAL,
    current_data,
    latest_rows,
    network_hourly,
    rain_24h,
)
from src.dominio import interpretacion as interp
from src.dominio.aqi import POLLUTANTS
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
              sub="Pronóstico extendido",
              actions=dcc.Link("Abrir el mapa del clima", href="/clima", className="link"), cls="grow"),
        panel("Aire", [html.Div(id="home-aire-fig"), html.Div(id="home-aire-pairs")],
              sub="Pronóstico extendido",
              actions=dcc.Link("Abrir el control del aire", href="/aire", className="link"), cls="grow"),
    ]),
    panel("Alertas activas", html.Div(id="home-alerts"),
          sub=(f"{ENTS} en Alerta GEC o peor. Datos preliminares de SINCA." if REAL
             else "Comunas en Alerta GEC o peor. Datos simulados, no estaciones físicas.")),
])


def _msg(text, error=False):
    return html.P(text, className="empty is-error" if error else "empty")


def _no_data(text, error=False):
    vacio = html.Div()
    return "Red de monitoreo", "", "", [], vacio, "", vacio, "", _msg(text, error)


def _forecast(fc, usual=False):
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


@callback(
    Output("home-forecast", "children"),
    Input("refresh", "n_intervals"), Input("modo", "data"),
)
def update_forecast(_, modo):
    return _forecast(pronostico_hoy(), normalizar(modo) == "usual")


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


def _armar_tarjetas(net: pd.DataFrame, estado, es_clima: bool, usual: bool) -> html.Div:
    dias_es = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
    hoy = hoy_local()
    tarjetas = []

    def _get_emoji(cielo):
        c = str(cielo).lower()
        if "lluvia" in c: return "🌧️"
        if "nublado" in c and "parcial" not in c: return "☁️"
        if "parcial" in c: return "⛅"
        return "☀️"

    def _crear_tarjeta_clima(label, t_max, t_min, cielo):
        return html.Div([
            html.Div(label, className="fc-day"),
            html.Div(_get_emoji(cielo), className="fc-icon"),
            html.Div(f"{t_max:.0f}°", className="fc-max"),
            html.Div(f"{t_min:.0f}°", className="fc-min"),
        ], className="forecast-card")

    def _crear_tarjeta_aire(label, cond, pm25, usual_mode):
        cond_txt = interp.NOMBRES[cond] if usual_mode else cond
        return html.Div([
            html.Div(label, className="fc-day"),
            html.Div(cond_txt, className="fc-cond-badge"),
            html.Div(f"{pm25:.0f} µg/m³", className="fc-pm25"),
        ], className=f"forecast-card c-{cond.lower()}")

    # 1. HISTÓRICO
    if net is not None and not net.empty:
        df_hist = net.copy()
        df_hist["fecha"] = df_hist["timestamp"].dt.date
        for fecha, group in df_hist.groupby("fecha"):
            label = f"{dias_es[fecha.weekday()]} {fecha.day:02d}"
            if es_clima:
                tarjetas.append(_crear_tarjeta_clima(label, group["temp"].max(), group["temp"].min(), "Despejado"))
            else:
                pm25 = group["pm25"].mean()
                cond = clasificar(group["pm10"].mean(), pm25)[1]
                tarjetas.append(_crear_tarjeta_aire(label, cond, pm25, usual))

    # 2. PRONÓSTICO
    if estado:
        for fecha, _, pron in estado.dias:
            if fecha <= hoy: continue
            label = f"{dias_es[fecha.weekday()]} {fecha.day:02d}"
            if es_clima:
                tarjetas.append(_crear_tarjeta_clima(label, pron.meteo.t_max, pron.meteo.t_min, pron.meteo.cielo))
            else:
                pm25 = pron.pm25
                cond = clasificar(pron.pm10, pm25)[1]
                tarjetas.append(_crear_tarjeta_aire(label, cond, pm25, usual))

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
    net_cond = clasificar(gec["pm10"].mean(), gec["pm25"].mean())[1]

    n_est = len(latest)
    n_st = int(latest["has_station"].sum()) if "has_station" in latest else n_est
    last = pd.Timestamp(latest["timestamp"].max())
    age_h = (pd.Timestamp.now(tz=last.tz) - last).total_seconds() / 3600
    guide = POLLUTANTS["pm25"][1]
    counts = tab["cond"].value_counts()
    pm25_red = gec["pm25"].mean()
    if age_h > 48:
        log.warning("Datos con %.0f h de antigüedad", age_h)

    clima_pairs = pairs([
        ("Temperatura media, 48 h", f"{net['temp'].mean():.1f} °C"),
        (f"{ENT} más cálida", st_link("clima", hottest["estacion"], f"{hottest['estacion']}, {hottest['temp']:.1f} °C")),
        (f"{ENT} más fría", st_link("clima", coldest["estacion"], f"{coldest['estacion']}, {coldest['temp']:.1f} °C")),
        ("Viento máximo", f"{windiest['viento']:.0f} km/h en {windiest['estacion']}"),
    ])

    if usual:
        desc = f"Así están el aire y el tiempo hoy en {region}. Más abajo tienes el detalle por comuna."
        status = f"Datos actualizados el {last:%d-%m-%Y a las %H:%M}."
        if age_h > 48:
            status += f" Atención: tienen {age_h:.0f} horas de antigüedad."
        metrics = [
            metric("Temperatura", f"{now['temp']:.0f} °C", f"Entre {coldest['temp']:.0f} y {hottest['temp']:.0f} °C según la {ENT.lower()}",
                   href="/clima", tip="kpi:temp"),
            metric("Humedad", f"{now['humedad']:.0f} %", f"{signed(now['humedad'] - prev24['humedad'], 0)} puntos respecto de ayer",
                   href="/clima", tip="kpi:humedad"),
            metric("Lluvia en 24 h", f"{rain.mean():.1f} mm", f"La mayor cantidad cayó en {rain.idxmax()}",
                   href="/clima", tip="kpi:lluvia"),
            metric("Aire hoy", interp.NOMBRES[net_cond], f"Nivel oficial: {net_cond}", href="/aire", tip="kpi:aqi"),
            metric(f"{ENTS} en alerta", f"{len(alerts)} de {n_est}", f"La más afectada: {worst['estacion']}",
                   href="/aire", tip="kpi:alertas"),
        ]
        aire_pairs = pairs([
            ("Todo el día respirando este aire", interp.cig_corto(pm25_red)),
            ("Una hora de trote", "≈ " + interp._cig(interp.cigarrillos_trote(pm25_red))),
            (f"{ENT} más afectada", st_link("aire", worst["estacion"], f"{worst['estacion']}: {interp.NOMBRES[worst['cond']].lower()}")),
            (f"{ENTS} por nivel", ", ".join(f"{interp.NOMBRES[c].lower()} {counts[c]}" for c in CONDICIONES if c in counts)),
        ])
        if alerts.empty:
            alert_view = _msg(f"Buenas noticias: ninguna {ENT.lower()} está en alerta ahora.")
        else:
            rows = [[r["estacion"], interp.NOMBRES[r["cond"]], interp.cig_corto(r["pm25_24"])] for _, r in alerts.head(4).iterrows()]
            alert_view = table([ENT, "Aire hoy", "Equivale a"], rows)
    else:
        if REAL:
            desc = (f"{n_est} estaciones de monitoreo SINCA en {region}. Aquí está el resumen; Clima y Aire muestran el "
                    f"detalle por estación. El material particulado es medido (preliminar, sin validar); la meteorología "
                    f"es del modelo Open-Meteo en la ubicación de cada estación.")
            status = f"{n_est} estaciones con PM2,5 reciente. Última medición {last:%d-%m-%Y %H:%M}."
        else:
            desc = (f"Esta red mide el clima de superficie y la calidad del aire en {n_est} comunas de {region}. "
                    f"Aquí está el resumen; Clima y Aire muestran el detalle por comuna. "
                    f"Las comunas son simuladas; no corresponden a estaciones físicas de monitoreo.")
            status = (f"{n_est} comunas: {n_st} con estación y {n_est - n_st} modeladas por IDW. "
                      f"Última medición {last:%d-%m-%Y %H:%M}.")
        if age_h > 48:
            status += f" Atención: datos con {age_h:.0f} h de antigüedad."
        metrics = [
            metric("Temperatura media", f"{now['temp']:.1f} °C",
                   f"De {coldest['temp']:.1f} a {hottest['temp']:.1f} °C entre {ENTS.lower()}", href="/clima", tip="kpi:temp"),
            metric("Humedad media", f"{now['humedad']:.0f} %",
                   f"{signed(now['humedad'] - prev24['humedad'], 0)} puntos desde ayer", href="/clima", tip="kpi:humedad"),
            metric("Lluvia en 24 h", f"{rain.mean():.1f} mm", f"Máximo {rain.max():.1f} mm en {rain.idxmax()}",
                   href="/clima", tip="kpi:lluvia"),
            metric("Condición de la red", net_cond, f"ICA medio {net_aqi} ({signed(now['aqi'] - prev24['aqi'], 0)} desde ayer)",
                   href="/aire", tip="kpi:aqi"),
            metric(f"{ENTS} en alerta", f"{len(alerts)} de {n_est}", f"Más crítica: {worst['estacion']}, {worst['cond']}",
                   href="/aire", tip="kpi:alertas"),
        ]
        aire_pairs = pairs([
            ("PM2.5 medio, ahora", f"{now['pm25']:.1f} µg/m³ ({now['pm25'] / guide:.1f} veces la guía OMS)"),
            (f"{ENT} más crítica", st_link("aire", worst["estacion"], f"{worst['estacion']}, {worst['cond']}")),
            (f"{ENTS} por condición", ", ".join(f"{c} {counts[c]}" for c in CONDICIONES if c in counts)),
            ("Condición de la red (24 h)", net_cond),
        ])
        if alerts.empty:
            alert_view = _msg(f"Sin alertas: ninguna {ENT.lower()} está en Alerta o peor.")
        else:
            records = [(r["estacion"], [r["estacion"], r["cond"], num(r["pm25_24"], 0), num(r["pm10_24"], 0), str(int(r["aqi"]))])
                       for _, r in alerts.head(4).iterrows()]
            alert_view = station_table([ENT, "Condición", "MP2,5 24 h", "MP10 24 h", "ICA"], records, None,
                                       page="aire", tip_mode=True, link_page="aire")
                                       
    # Obtener el pronóstico
    try:
        from src.boletin.prototipo import obtener_estado
        estado = obtener_estado()
    except Exception as e:  # noqa: BLE001
        log.warning("No se pudo obtener el pronóstico: %s", e)
        estado = None

    # Armar las tarjetas usando la función que respeta el estilo base
    clima_tarjetas = _armar_tarjetas(net, estado, es_clima=True, usual=usual)
    aire_tarjetas = _armar_tarjetas(net, estado, es_clima=False, usual=usual)

    return (greeting(), desc, status, metrics,
            clima_tarjetas, clima_pairs,
            aire_tarjetas, aire_pairs, alert_view)
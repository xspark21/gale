from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pandas as pd
from dash import dcc, html

from src.datos import series
from src.dominio import clima_comunal, gases, gec
from src.dominio import interpretacion as interp
from src.dominio.aqi import POLLUTANTS
from src.dominio.clima_comunal import cielo_wmo
from src.dominio.comuna import Estado
from src.dominio.escalas import comparar
from src.dominio.medidas import NOTA_FUENTES
from src.ui.boletin import (
    comp_hero,
    comp_panel_autoridad,
    comp_panel_recomendaciones,
    comp_tabla_umbrales,
)
from src.ui.components import GRAPH_CONFIG, aire_series, aire_stats, num, pronostico_figura, table
from src.ui.escalas import NOTA as NOTA_ESCALAS
from src.ui.escalas import comp_escalas, comp_niveles, leer, tabla_epa
from src.ui.iconos import CIELO, icono
from src.ui.tema import RANGO_T

MAX_ANTIGUEDAD_H = 12
# en style y no en una clase: Dash pone height:100% en línea y el gráfico queda en 0 al cambiar de comuna
ALTO_GRAFICO = {"height": "420px"}


def _c(cond: str) -> str:
    return f"c-{cond.lower()}"


def _lista(items, evitar: bool = False):
    return html.Ul([html.Li(t) for t in items], className="bl-list is-avoid" if evitar else "bl-list")


def condicion(e: Estado) -> str | None:
    if e.dia:
        return e.dia.clas.condicion
    return e.estimado["cond"] if e.estimado else None


def es_estimada(e: Estado) -> bool:
    return e.dia is None and e.estimado is not None


def boton_estacion(nombre: str) -> html.Button:
    return html.Button(nombre, className="link-estacion", type="button", title=f"Ver la estación {nombre}",
                       **{"data-accion": "estacion", "data-estacion": nombre})


def fuente(e: Estado) -> list:
    if e.dia:
        aire = ["Aire de la estación ", boton_estacion(e.dia.estacion),
                f", a {e.distancia_km:.0f} km · {e.dia.medido:%H:%M}"]
    elif e.estimado:
        aire = ["Aire estimado por el modelo CAMS"]
    else:
        aire = ["Sin datos de MP2,5"]
    return [*aire, " · Clima: Open-Meteo" if e.ahora else " · Sin pronóstico"]


def aviso_episodio(estacion: str, cond: str, sin_mp25: bool) -> str:
    if sin_mp25:
        return f"Una estación de la comuna, {estacion}, está en {cond} por MP10 (escala chilena). No tiene datos de MP2,5."
    return f"Otra estación de la comuna, {estacion}, está en {cond} (escala chilena)."


def alerta(e: Estado) -> html.Div | None:
    return html.Div(aviso_episodio(*e.episodio), className="bl-notice is-warn", role="status") if e.episodio else None


def avisos(e: Estado, escala: str | None = None) -> list:
    out = []
    if e.dia is None and e.estimado:
        lejos = (f"La estación con MP2,5 más cercana está a {e.distancia_km:.0f} km, demasiado lejos para tu comuna. "
                 if e.distancia_km is not None else "")
        out.append((f"{lejos}La calidad del aire que ves es una estimación del modelo CAMS, no una medición: tómala como "
                    "orientación.", "warn"))
    elif e.dia is None:
        out.append(("No hay MP2,5 medido cerca de tu comuna ni estimado por el modelo.", "warn"))
    else:
        if not e.representativa:
            out.append((f"Tu comuna es extensa: su estación está a {e.distancia_km:.0f} km del centro. Lejos de ella, el "
                        "aire puede ser distinto.", "info"))
        if datetime.now(timezone.utc) - e.dia.medido > timedelta(hours=MAX_ANTIGUEDAD_H):
            out.append((f"La última medición de aire tiene más de {MAX_ANTIGUEDAD_H} h.", "warn"))
    return [html.Div(t, className=f"bl-notice is-{tipo}", role="status") for t, tipo in out]


def _par(breve, tecnico: str, cls: str = "") -> html.Div:
    return html.Div([html.Div(breve, className=f"brief {cls}".strip()), html.Div(tecnico, className="tech cifra")],
                    className="par")


def _viento(kmh: float) -> str:
    return "Calma" if kmh < 6 else "Brisa suave" if kmh < 20 else "Brisa" if kmh < 35 else "Viento fuerte"


def _humedad(rh: float) -> str:
    return "Aire seco" if rh < 35 else "Normal" if rh < 70 else "Aire húmedo"


def _pct(v: float, guia: float) -> str:
    return f"{v / guia * 100:.0f} % de la guía OMS"


def _medida(nombre: str, v: float, decimales: int, sufijo: str, guia: float) -> str:
    return f"{nombre} sin dato" if pd.isna(v) else f"{nombre} {num(v, decimales)} µg/m³{sufijo} · {_pct(v, guia)}"


def _rumbo(grados: float) -> str:
    return ("N", "NE", "E", "SE", "S", "SO", "O", "NO")[int((grados % 360 + 22.5) // 45) % 8]


RUMBOS = {"N": "norte", "NE": "noreste", "E": "este", "SE": "sureste", "S": "sur", "SO": "suroeste", "O": "oeste",
          "NO": "noroeste"}
VENTILA = ("Bueno", "Regular", "Alerta")


def _aire(e: Estado) -> tuple[float, float, str, str]:
    if es_estimada(e):
        pm25, pm10 = e.estimado["pm25"], e.estimado["pm10"]
        origen = (f"Promedio de 24 h del modelo CAMS (Open-Meteo) en el centro de la comuna ({e.lat:.3f}, {e.lon:.3f}), "
                  "celda de ~10 a 40 km. Estimación, no medición.")
        return pm25, pm10, gec.clasificar(pm10, pm25).determinante, origen
    d = e.dia
    origen = (f"Promedio de 24 h en la estación {d.estacion}, a {e.distancia_km:.1f} km · medido "
              f"{d.medido:%d/%m %H:%M} · SINCA, dato preliminar")
    return d.pm25, d.pm10, d.clas.determinante, origen


def hero(e: Estado, mascota=None, escala: str | None = None) -> html.Section:
    cond = condicion(e)
    if cond is None:
        return html.Section([html.H2("Sin datos de MP2,5 en tu comuna", className="hero-frase")], className="bl-hero")
    estimada = es_estimada(e)
    origen = _aire(e)[3]
    lec = leer(cond, e.escalas, escala)
    return html.Section([
        html.Div([
            html.P(f"{lec.nombre} · {'estimado por modelo' if estimada else lec.detalle}",
                   className="bl-kicker"),
            html.H2(lec.titular, className="hero-frase"),
            comp_niveles(lec),
            comp_escalas(cond, e.escalas),
            _par(["Mantén ", html.Kbd("Shift"), " o pulsa ", html.Kbd("D"), " para ver las cifras"], origen,
                 "pista-shift"),
        ], className="hero-texto"),
        html.Div(mascota, className="hero-mascota") if mascota is not None else None,
    ], className=f"bl-hero {lec.clase}{' is-estimado' if estimada else ''}")


def tile(ico: str, valor: str, etiqueta: str, detalle, cifra: str | None = None, cls: str = "",
          ico_cls: str = "", ico_style: dict | None = None) -> html.Details:
    return html.Details([
        html.Summary([
            icono(ico, ico_cls, ico_style),
            html.Span([html.Span(valor, className="tile-v"),
                       _par(etiqueta, cifra or etiqueta, "tile-k") if cifra else html.Span(etiqueta, className="tile-k")],
                      className="tile-txt"),
        ], className="tile-cara"),
        html.Div([html.P(detalle), html.P(cifra, className="tile-cifra") if cifra else None], className="tile-pop"),
    ], className=f"tile {cls}".strip())


def _tiles_tiempo(e: Estado) -> list:
    a, hoy = e.ahora, e.dias.iloc[0]
    cielo = cielo_wmo(a["codigo"])
    lluvia = hoy["prob_lluvia"]
    rumbo = _rumbo(a["wd"])
    return [
        tile(CIELO[cielo], f"{a['T']:.0f}°", cielo, f"Hoy entre {hoy['tmin']:.0f}° y {hoy['tmax']:.0f}°.",
              f"Open-Meteo en ({e.lat:.3f}, {e.lon:.3f}) · código WMO {a['codigo']:.0f}"),
        tile("paraguas", f"{lluvia:.0f} %", "Lluvia hoy",
              "Sin lluvia prevista." if lluvia < 20 else "Puede que llueva: ten un paraguas a mano." if lluvia < 60
              else "Lo más probable es que llueva.",
              f"{hoy['lluvia_mm']:.1f} mm en el día · {a['precip']:.1f} mm/h ahora",
              cls="is-activo" if lluvia >= 50 else ""),
        tile("flecha", f"{a['ws']:.0f} km/h", _viento(a["ws"]),
              f"Sopla desde el {RUMBOS[rumbo]} (la flecha apunta hacia dónde va). Máximo de hoy: "
              f"{hoy['viento_max']:.0f} km/h.", f"desde {a['wd']:.0f}° ({rumbo})",
              ico_style={"transform": f"rotate({(a['wd'] + 180) % 360:.0f}deg)"}),
        tile("gota", f"{a['RH']:.0f} %", _humedad(a["RH"]),
              "Humedad relativa del aire ahora." + (" Con aire seco, toma agua y humecta los ojos." if a["RH"] < 35
                                                    else ""),
              f"humedad relativa · precip. {a['precip']:.1f} mm/h", ico_cls="nivel",
              ico_style={"--nivel": f"{a['RH']:.0f}%"}),
    ]


def _tiles_aire(e: Estado, cond: str, escala: str | None) -> list:
    pm25, pm10, det, _ = _aire(e)
    sufijo = " (estimado)" if es_estimada(e) else ""
    cig = interp.cig_corto(pm25).replace(" cigarrillo al día", "").replace(" al día", "")
    lec = leer(cond, e.escalas, escala)
    nivel, cond, c = cond, lec.consejo, lec.clase
    return [
        tile("correr", interp.DEPORTE[cond][0], "Entrenar afuera", interp.DEPORTE[cond][1],
              _medida("MP2,5", pm25, 1, sufijo, POLLUTANTS["pm25"][1]), c),
        tile("ventana" if cond in VENTILA else "ventana-cerrada", interp.VENTANAS[cond][0], "Ventanas",
              interp.VENTANAS[cond][1], _medida("MP10", pm10, 0, sufijo, POLLUTANTS["pm10"][1]), c),
        tile("mascarilla-no" if cond == "Bueno" else "mascarilla", interp.MASCARILLA[cond][0], "Mascarilla",
              interp.MASCARILLA[cond][1], f"Nivel GEC {nivel} · determina {det}", c),
        tile("cigarrillo", cig, "cigarrillos al día",
              interp.NOTA_EQUIVALENCIA,
              f"{num(pm25, 1)} µg/m³ en 24 h ÷ {interp.CIG_PM25_DIA:.0f} µg/m³ por cigarrillo", c),
    ]


def mosaico(e: Estado, escala: str | None = None) -> html.Div:
    grupos = []
    cond = condicion(e)
    if cond:
        grupos.append(("Hoy" + (" · estimado" if es_estimada(e) else ""), _tiles_aire(e, cond, escala)))
    if e.ahora and not e.dias.empty:
        grupos.append(("Ahora", _tiles_tiempo(e)))
    return html.Div([html.Section([html.H3(t, className="grupo-titulo"), html.Div(tiles, className="mosaico")])
                     for t, tiles in grupos], className="mosaicos")


def que_hacer(e: Estado, escala: str | None = None) -> html.Details:
    cond = condicion(e)
    hacer, evitar = (interp.consejo(leer(cond, e.escalas, escala).consejo)[1:] if cond else ([], []))
    if not e.dias.empty:
        hoy = e.dias.iloc[0]
        hacer = [*hacer, *interp.consejos_del_tiempo(hoy["tmax"], hoy["tmin"], hoy["prob_lluvia"], hoy["lluvia_mm"],
                                                     hoy["viento_max"], e.o3, gases.GUIA_O3)]
    gas = [f"{n} {num(v, 0)} ppb ({_pct(v, g)})" for n, v, g in
           (("O₃ 8 h", e.o3, gases.GUIA_O3), ("NO₂ 8 h", e.no2, POLLUTANTS["no2"][1])) if v is not None]
    return html.Details([
        html.Summary([html.Span("Consejos de hoy"), html.Span(f"{len(hacer) + len(evitar)}", className="sec-n")],
                     className="sec-cab"),
        html.Div([
            html.Div("Conviene", className="bl-subhead"), _lista(hacer),
            *([html.Div("Evita", className="bl-subhead"), _lista(evitar, True)] if evitar else []),
            _par("", " · ".join(gas)) if gas else None,
        ], className="sec-cuerpo"),
    ], className="sec")


def _color_t(t: float) -> str:
    return f"var(--t-{min(max(round(t), RANGO_T[0]), RANGO_T[1])})"


def proximos(e: Estado, escala: str | None = None) -> html.Div:
    if e.dias.empty:
        return html.P("Aún no hay pronóstico para esta comuna.", className="bl-note")
    g0, g1 = float(e.dias["tmin"].min()), float(e.dias["tmax"].max())
    ancho = max(g1 - g0, 1.0)
    filas = []
    for d in e.dias.itertuples():
        x0, x1 = (d.tmin - g0) / ancho * 100, (d.tmax - g0) / ancho * 100
        aire = leer(d.aire, comparar(d.pm25, d.pm10), escala) if isinstance(d.aire, str) else None
        detalle = [f"{d.cielo}. Entre {d.tmin:.0f}° y {d.tmax:.0f}°.",
                   f"Lluvia {d.prob_lluvia:.0f} % · {d.lluvia_mm:.1f} mm. Viento máximo {d.viento_max:.0f} km/h."]
        if aire:
            detalle.append(f"Aire estimado: {aire.nombre} (MP2,5 ~{d.pm25:.0f}, MP10 ~{d.pm10:.0f} µg/m³, "
                           "modelo CAMS).")
        filas.append(html.Details([
            html.Summary([
                html.Span(d.etiqueta, className="dia-n"),
                icono(CIELO[d.cielo], "dia-ico"),
                html.Span(f"{d.prob_lluvia:.0f} %" if d.prob_lluvia >= 20 else "", className="dia-lluvia"),
                html.Span(f"{d.tmin:.0f}°", className="dia-min"),
                html.Span(html.I(style={"left": f"{x0:.0f}%", "width": f"{max(x1 - x0, 4):.0f}%",
                                        "background": f"linear-gradient(90deg, {_color_t(d.tmin)}, {_color_t(d.tmax)})"}),
                          className="dia-rango"),
                html.Span(f"{d.tmax:.0f}°", className="dia-max"),
                html.Span(className=f"dia-aire {aire.clase}" if aire else "dia-aire",
                          title=f"Aire estimado: {aire.nombre}" if aire else "Sin estimación de aire"),
            ], className="dia-fila"),
            html.Div([html.P(t) for t in detalle], className="dia-cuerpo"),
        ], className="dia"))
    return html.Div(filas, className="dias")


def _gases(e: Estado) -> html.Div:
    filas = [[n, num(v, 1), f"{g} ppb", f"{v / g * 100:.0f} %"]
             for n, v, g in (("O₃ (8 h)", e.o3, gases.GUIA_O3), ("NO₂ (8 h)", e.no2, 13)) if v is not None]
    if not filas:
        return html.P(f"La estación {e.dia.estacion} no mide ozono ni NO₂.", className="bl-note")
    return table(["Gas", "Media", "Guía OMS", "% de la guía"], filas)


def _pronostico_horario(e: Estado, theme: str | None) -> html.Div:
    horas = clima_comunal.horas(e.comuna)
    if horas.empty:
        return html.Div()
    return html.Div([
        html.H3(f"Pronóstico por hora · {e.comuna}", className="bl-card-title"),
        dcc.Graph(figure=pronostico_figura(horas, clima_comunal.hora_actual(), theme), config=GRAPH_CONFIG,
                  style=ALTO_GRAFICO),
        html.P("Modelo Open-Meteo en el centro de la comuna, actualizado cada 6 h. La línea punteada marca la hora "
               "actual. Es un modelo, no una medición: en comunas grandes o de montaña puede diferir bastante.",
               className="bl-note"),
    ], className="bl-card")


def tecnico(e: Estado, theme: str | None) -> html.Div:
    if e.dia is None:
        cuerpo = [html.P("No hay una estación con MP2,5 cerca de esta comuna.", className="bl-note")]
        if e.estimado:
            filas = [[n, num(v, 1), u] for n, v, u in (("MP2,5 · 24 h", e.estimado["pm25"], "µg/m³"),
                                                       ("MP10 · 24 h", e.estimado["pm10"], "µg/m³"),
                                                       ("O₃ · 8 h", e.estimado["o3"], "ppb"),
                                                       ("NO₂ · 8 h", e.estimado["no2"], "ppb"))]
            cuerpo = [html.Div([html.H3(f"Aire estimado · {e.comuna}", className="bl-card-title"),
                                table(["Contaminante", "Modelo", "Unidad"], filas),
                                html.P(clima_comunal.NOTA_MODELO_AIRE, className="bl-note")], className="bl-card")]
        return html.Div([*cuerpo, _pronostico_horario(e, theme)], className="tecnico-cuerpo")
    cond = e.dia.clas.condicion
    df = series.current_data(e.dia.region)
    serie = df[df["estacion"] == e.dia.estacion]
    return html.Div([
        comp_hero(e.dia.clas, e.dia),
        html.Div([
            html.Div([html.H3("Gases", className="bl-card-title"), _gases(e)], className="bl-card"),
            html.Div([html.H3("¿Cómo se clasifica?", className="bl-card-title"), comp_tabla_umbrales(cond)],
                     className="bl-card"),
        ], className="tecnico-grid"),
        html.Div([html.H3("El mismo aire en otras escalas", className="bl-card-title"), comp_escalas(cond, e.escalas),
                  tabla_epa(), html.P(NOTA_ESCALAS, className="bl-note")], className="bl-card"),
        html.Div([
            html.H3(f"Estadísticos de 24 h · {e.dia.estacion}", className="bl-card-title"),
            aire_stats(serie, series.ALERT_AQI) if not serie.empty else None,
            html.P("Un valor por hora. SINCA publica el MP2,5 y el MP10 como promedio de las últimas 24 h, y el O₃ y el NO₂ de cada "
                   "hora. Guías OMS 2021: MP y NO₂ de 24 h, O₃ de 8 h. Horas sobre guía: de las últimas 24. P95: percentil "
                   "95. El ICA es el de la EPA para ese MP2,5.", className="bl-note"),
        ], className="bl-card"),
        html.Div([
            html.H3(f"Últimas 48 h · {e.dia.estacion}", className="bl-card-title"),
            dcc.Graph(figure=aire_series(df, e.dia.estacion, theme), config=GRAPH_CONFIG, style=ALTO_GRAFICO),
        ], className="bl-card"),
        _pronostico_horario(e, theme),
        html.Div([comp_panel_recomendaciones(cond), comp_panel_autoridad(cond)], className="tecnico-grid"),
        html.Div([html.H3("Fuentes y notas", className="bl-card-title"),
                  html.P(NOTA_FUENTES, className="bl-note"), html.P(clima_comunal.NOTA_MODELO_AIRE, className="bl-note"),
                  html.P(interp.NOTA_EQUIVALENCIA, className="bl-note")],
                 className="bl-card"),
    ], className="tecnico-cuerpo")


def resumen_corto(e: Estado, escala: str | None = None) -> list:
    cond = condicion(e)
    t = f"{e.ahora['T']:.0f}° · " if e.ahora else ""
    lec = leer(cond, e.escalas, escala) if cond else None
    aire = f"{lec.nombre} ({lec.detalle}{', estimado' if es_estimada(e) else ''})" if lec else "sin datos de MP2,5"
    return [html.H3(e.comuna, className="bl-card-title"), html.P(f"{t}{aire}", className="bl-lead"),
            html.P(lec.titular if lec else "", className="bl-note"),
            comp_escalas(cond, e.escalas) if cond else None,
            alerta(e)]


def vacio_region() -> html.P:
    return html.P("Sin estaciones con MP2,5 en esta región.", className="bl-note")

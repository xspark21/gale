from __future__ import annotations

from datetime import datetime, timedelta, timezone

from dash import html

from src.dominio import interpretacion as interp
from src.dominio.condicion import Dia, Meteo
from src.dominio.gec import COLORES, CONDICIONES, UMBRALES, Clasificacion, en_periodo_gec
from src.dominio.medidas import ACCIONES, MEDIDAS, NOTA_FUENTES

MAX_ANTIGUEDAD_H = 12
MIN_HORAS = 18

CIELOS = {"Despejado": "☀️", "Parcialmente nublado": "⛅", "Nublado": "☁️", "Lluvia": "🌧️"}
COND_VARS = ":root{" + "".join(f"--c-{c.lower()}:{COLORES[c][0]};--on-c-{c.lower()}:{COLORES[c][1]};" for c in CONDICIONES) + "}"

VENT_EFECTO = {
    "Buena": "La atmósfera dispersa los contaminantes.",
    "Regular": "La dispersión es parcial.",
    "Mala": "Poca dispersión: los contaminantes se acumulan.",
}
VENT_COND = {"Buena": "Bueno", "Regular": "Regular", "Mala": "Preemergencia"}


def efecto_viento(v: float) -> str:
    if v < 1.5:
        return "Poco viento: el aire se limpia poco."
    if v < 3.5:
        return "Viento moderado: ayuda en parte a limpiar el aire."
    return "Viento fuerte: ayuda a limpiar el aire."


def _c(cond: str) -> str:
    return f"c-{cond.lower()}"


def _v(x: float) -> str:
    return "–" if x != x else f"{x:.0f}"


def _lista(items, evitar: bool = False):
    return html.Ul([html.Li(t) for t in items], className="bl-list is-avoid" if evitar else "bl-list")


def _aviso(texto: str, tipo: str = "warn", etiqueta: str = ""):
    return html.Div([html.B(etiqueta) if etiqueta else None, html.Span(texto)], className=f"bl-notice is-{tipo}", role="status")


def _card(titulo: str, *hijos):
    return html.Div([html.H3(titulo, className="bl-card-title"), *hijos], className="bl-card")


def comp_barra(valor: float, contaminante: str) -> html.Div:
    cortes = [getattr(u, contaminante) for u in reversed(UMBRALES)]
    vmax = cortes[-1] * 1.25
    limites = [0, *cortes, vmax]
    segmentos = [
        html.Div(className=f"bl-bar-seg {_c(c)}", style={"--w": f"{limites[k + 1] - limites[k]:g}"})
        for k, c in enumerate(CONDICIONES)
    ]
    pos = min(max(valor, 0) / vmax, 1) * 100
    return html.Div(
        [
            html.Div(className="bl-bar-marker", style={"--pos": f"{pos:.1f}%"}),
            html.Div(segmentos, className="bl-bar-track"),
            html.Div([html.Span(f"{v:g}", style={"--x": f"{v / vmax * 100:.1f}%"}) for v in cortes], className="bl-bar-ticks"),
        ],
        className="bl-bar",
        role="img",
        **{"aria-label": f"{valor:.0f} µg/m³ sobre la escala de condiciones"},
    )


def _bloque_pm(titulo: str, valor: float, contaminante: str, cond: str | None, es_det: bool):
    if cond is None:
        return html.Div([html.Div(titulo, className="bl-pm-title"), html.Div("Esta estación no lo mide.", className="bl-note")],
                        className="bl-pm-block")
    return html.Div(
        [
            html.Div(titulo, className="bl-pm-title"),
            html.Div([html.Span(_v(valor), className="bl-pm-value"), html.Span("µg/m³ · prom. 24 h", className="bl-pm-unit")]),
            html.Div([html.Span(cond, className="bl-tag"), html.Span("Determina", className="bl-det") if es_det else None]),
            comp_barra(valor, contaminante),
        ],
        className=f"bl-pm-block {_c(cond)}",
    )


def comp_vigencia(dia: Dia, modo: str, ahora: datetime | None = None) -> html.Div:
    ahora = ahora or datetime.now(timezone.utc)
    bloques = []
    if modo != "usual":
        bloques.append(html.Div(f"SINCA · {dia.estacion} · {dia.region} · {dia.medido:%d/%m %H:%M}", className="bl-meta"))
    if ahora - dia.medido > timedelta(hours=MAX_ANTIGUEDAD_H):
        bloques.append(_aviso(f"Datos con más de {MAX_ANTIGUEDAD_H} h de antigüedad.", "warn", "Desactualizado"))
    if dia.n_horas < MIN_HORAS:
        bloques.append(_aviso(f"El promedio usa {dia.n_horas} de las últimas 24 horas.", "info", "Cobertura"))
    return html.Div(bloques, className="bl-vigencia")


def comp_escala(activa: str) -> html.Ol:
    return html.Ol(
        [
            html.Li(html.Span(c), className=_c(c) + (" is-active" if c == activa else ""), title=c,
                    **({"aria-current": "true"} if c == activa else {}))
            for c in CONDICIONES
        ],
        className="bl-scale",
    )


def comp_hero(clas: Clasificacion, dia: Dia) -> html.Section:
    cond = clas.condicion
    u = next((x for x in UMBRALES if x.condicion == cond), None)
    icap = f"ICAP ≥ {u.icap}" if u else f"ICAP < {UMBRALES[-1].icap}"
    det = clas.determinante
    return html.Section(
        [
            html.Div([
                html.P(f"Calidad del aire medida (24 h) · {dia.etiqueta}", className="bl-kicker"),
                html.H2(cond, className="bl-cond"),
                html.P(ACCIONES[cond][0], className="bl-lead"),
                comp_escala(cond),
                html.P(f"{icap} · Determina {det}, el más desfavorable de los dos.", className="bl-basis"),
            ]),
            html.Div(
                [
                    _bloque_pm("MP2,5 (partículas finas)", dia.pm25, "pm25", clas.cond_pm25, "MP2,5" in det),
                    _bloque_pm("MP10", dia.pm10, "pm10", clas.cond_pm10, "MP10" in det),
                ],
                className="bl-pm",
            ),
        ],
        className=f"bl-hero {_c(cond)}",
    )


def comp_acciones(cond: str, dia: Dia) -> html.Div:
    _, hacer, evitar = ACCIONES[cond]
    cols = [html.Div([html.Div("Conviene", className="bl-subhead"), _lista(hacer)])]
    if evitar:
        cols.append(html.Div([html.Div("Evita", className="bl-subhead"), _lista(evitar, True)]))
    extra = []
    if not en_periodo_gec(dia.medido.date()) and cond in ("Alerta", "Preemergencia", "Emergencia"):
        extra.append(_aviso("Fuera del período GEC (1 mayo – 31 agosto): medidas coercitivas sujetas a resolución.", "info", "Nota"))
    return _card("Qué hacer", html.Div(cols, className="bl-two"), *extra)


def _fact(etiqueta: str, valor: str, efecto: str = "", cond: str = ""):
    v = html.Span(valor, className=f"bl-tag {_c(cond)}") if cond else html.Div(valor, className="bl-fact-v")
    return html.Div([html.Dt(etiqueta), html.Dd([v, html.Div(efecto, className="bl-fact-e") if efecto else None])], className="bl-fact")


def comp_meteo(m: Meteo) -> html.Div:
    hechos = [
        _fact("Cielo (estimado)", m.cielo),
        _fact("Temperatura", f"{m.t_min:.0f}° mín. / {m.t_max:.0f}° máx."),
        _fact("Viento", f"{m.viento_dir} · {m.viento_ms:.1f} m/s ({m.viento_ms * 3.6:.0f} km/h)", efecto_viento(m.viento_ms)),
        _fact("Ventilación", m.ventilacion, VENT_EFECTO[m.ventilacion], VENT_COND[m.ventilacion]),
    ]
    if m.lluvia_mm > 0:
        hechos.append(_fact("Lluvia en 24 h", f"{m.lluvia_mm:.1f} mm", "La lluvia arrastra partículas." if m.lluvia_mm >= 1 else ""))
    return _card("El tiempo y qué significa", html.Dl(hechos, className="bl-facts"))


def comp_tabla_umbrales(activa: str) -> html.Div:
    filas = [("Bueno", f"< {UMBRALES[-1].icap}", f"< {UMBRALES[-1].pm10:g}", f"< {UMBRALES[-1].pm25:g}")]
    filas += [(u.condicion, f"≥ {u.icap}", f"≥ {u.pm10:g}", f"≥ {u.pm25:g}") for u in reversed(UMBRALES)]
    rows = [
        html.Tr(
            [html.Td(html.Span(c, className="bl-tag")), html.Td(icap), html.Td(p10), html.Td(p25)],
            className=_c(c) + (" is-active" if c == activa else ""),
            **({"aria-current": "true"} if c == activa else {}),
        )
        for c, icap, p10, p25 in filas
    ]
    cab = html.Tr([html.Th(t) for t in ("Condición", "ICAP", "MP10 · 24 h [µg/m³]", "MP2,5 · 24 h [µg/m³]")])
    return html.Div([
        html.Div(html.Table([html.Thead(cab), html.Tbody(rows)], className="bl-table"), className="bl-tablewrap"),
        html.P("Cada contaminante alcanza la condición cuyo umbral iguala o supera; la condición final es la más desfavorable.",
               className="bl-note"),
    ])


def comp_hero_usual(clas: Clasificacion, dia: Dia) -> html.Section:
    cond, m = clas.condicion, dia.meteo
    deporte_v, deporte_e = interp.DEPORTE[cond]
    vent_v, _ = interp.VENTANAS[cond]
    tiempo = f"{m.cielo} · {m.t_min:.0f}° a {m.t_max:.0f}°C · Ventilación {m.ventilacion.lower()}"
    return html.Section(
        [
            html.Div([
                html.P(f"{dia.etiqueta} · {tiempo}", className="bl-kicker"),
                html.H2(interp.consejo(cond)[0], className="bl-cond", style={"fontSize": "clamp(1.35rem, 2.2vw, 1.75rem)"}),
                html.P(f"Calidad del aire: {interp.NOMBRES[cond]} (nivel oficial {cond}).", className="bl-lead"),
            ]),
            html.Div(
                [
                    html.Div([html.Div("Salir a entrenar", className="us-stat-label"),
                              html.Div(deporte_v, className="us-stat-val"), html.Div(deporte_e, className="us-stat-sub")]),
                    html.Div([html.Div("Ventanas", className="us-stat-label"),
                              html.Div(vent_v, className="us-stat-val"), html.Div(f"Nivel oficial: {cond}", className="us-stat-sub")]),
                    html.Div([html.Div("Carga estimada", className="us-stat-label"),
                              html.Div(interp.cig_corto(dia.pm25), className="us-stat-val"),
                              html.Div(interp.equivalencia_trote(dia.pm25), className="us-stat-sub")]),
                ],
                className="us-hero-stats",
            ),
        ],
        className=f"bl-hero {_c(cond)}",
    )


def comp_zonas_actividad_usual(cond: str, dia: Dia, comunas: list[str]) -> html.Section:
    comunas_txt = ", ".join(comunas) or "sin estaciones con datos"
    cerca = f"cerca de {comunas_txt}" if comunas else "en tu zona"
    calor = dia.meteo.t_max >= 28

    if cond in ("Bueno", "Regular"):
        filas = [
            ("Trekking", f"Cerros {cerca}",
             "Con calor, sal antes de las 10:00 o después de las 18:00." if calor else "Sin restricciones por el aire."),
            ("Caminar", f"Parques y plazas {cerca}",
             "Sin restricciones por el aire." if cond == "Bueno" else "Prefiere calles con poco tráfico."),
            ("Trotar", f"Parques {cerca}, lejos de avenidas", "Ritmo normal." if cond == "Bueno" else "Ritmo suave, lejos de avenidas."),
        ]
    elif cond == "Alerta":
        filas = [
            ("Trekking", f"Solo rutas cortas {cerca}", "Elige una ruta corta y sin pendiente fuerte."),
            ("Caminar", f"Plazas {cerca}", "Caminata breve, fuera de las horas punta."),
            ("Trotar", "Bajo techo", "Evita el esfuerzo intenso al aire libre."),
        ]
    else:
        filas = [
            ("Trekking", "Posterga la salida", f"Nivel {cond}: no subas cerros hoy."),
            ("Caminar", "Solo traslados necesarios", "Pasa el menor tiempo posible afuera."),
            ("Trotar", "Bajo techo", f"Nivel {cond}: no trotes al aire libre."),
        ]

    return html.Section(
        [
            html.Div([html.H3("Dónde conviene salir", className="us-section-title"),
                      html.P(f"Menor MP2,5 ahora: {comunas_txt}", className="us-section-meta")],
                     className="us-section-head"),
            html.Div(
                [html.Div([html.Div(act, className="us-activity-name"), html.Div(donde, className="us-activity-where"),
                           html.P(por, className="us-activity-why")], className="us-activity-col")
                 for act, donde, por in filas],
                className="us-activity-list",
            ),
        ],
        className="us-section",
    )


def comp_panel_autoridad(cond: str) -> html.Div:
    return _card(f"Medidas de la autoridad · {cond}", _lista(MEDIDAS[cond]["autoridad"]))


def comp_panel_recomendaciones(cond: str) -> html.Div:
    todas = []
    for grupo, items in MEDIDAS[cond]["personas"].items():
        todas += [html.Div(grupo, className="bl-subhead"), _lista(items)]
    return _card("Recomendaciones por grupo", *todas)


def comp_error(mensaje: str) -> html.Div:
    return html.Div(
        [html.Strong(mensaje), html.P("Intenta de nuevo en unos minutos. Oficial: sinca.mma.gob.cl y airerm.mma.gob.cl.", className="bl-note")],
        className="bl-notice is-error bl-error",
        role="alert",
    )


def construir_vista(dia: Dia, modo: str, comunas: list[str]) -> tuple[html.Div, html.Div]:
    clas = dia.clas
    c = clas.condicion
    if modo == "usual":
        cuerpo = html.Div(
            html.Div([comp_hero_usual(clas, dia), comp_zonas_actividad_usual(c, dia, comunas)], className="us-col-main"),
            className="bl-body is-usual us-editorial-grid",
        )
    else:
        cols = [
            html.Div([html.Div(comp_acciones(c, dia), className="bl-cell o1"),
                      html.Div(_card("¿Cómo se clasifica?", comp_tabla_umbrales(c)), className="bl-cell o5")], className="bl-col"),
            html.Div([html.Div(comp_meteo(dia.meteo), className="bl-cell o2"),
                      html.Div(comp_panel_recomendaciones(c), className="bl-cell o4")], className="bl-col"),
            html.Div([html.Div(comp_panel_autoridad(c), className="bl-cell o3"),
                      html.Div(_card("Fuentes y notas", html.P(NOTA_FUENTES, className="bl-note")), className="bl-cell o6")],
                     className="bl-col"),
        ]
        cuerpo = html.Div([comp_hero(clas, dia), html.Div(cols, className="bl-grid")], className="bl-body")
    return comp_vigencia(dia, modo), cuerpo


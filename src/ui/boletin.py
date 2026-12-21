from __future__ import annotations

from dash import html

from src.dominio.condicion import Dia
from src.dominio.gec import CONDICIONES, UMBRALES, Clasificacion
from src.dominio.medidas import ACCIONES, MEDIDAS

MAX_ANTIGUEDAD_H = 12
CIELOS = {"Despejado": "☀️", "Parcialmente nublado": "⛅", "Nublado": "☁️", "Lluvia": "🌧️", "Nieve": "🌨️"}

def _c(cond: str) -> str:
    return f"c-{cond.lower()}"


def _v(x: float) -> str:
    return "–" if x != x else f"{x:.0f}"


def _lista(items, evitar: bool = False):
    return html.Ul([html.Li(t) for t in items], className="bl-list is-avoid" if evitar else "bl-list")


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


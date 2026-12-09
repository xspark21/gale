"""Mapa de las estaciones de monitoreo (Región Metropolitana).

Cada estación se pinta según la condición que le corresponde con la tabla de clasificación:

    Condición       ICAP     MP10 · 24 h   MP2,5 · 24 h
    Bueno           < 100    < 130         < 50
    Regular         ≥ 100    ≥ 130         ≥ 50
    Alerta          ≥ 200    ≥ 180         ≥ 80
    Preemergencia   ≥ 300    ≥ 230         ≥ 110
    Emergencia      ≥ 500    ≥ 330         ≥ 170

La condición final es la más desfavorable de los dos contaminantes (lo resuelve `clasificar`).
Los colores y umbrales salen del prototipo (ESTILO / UMBRALES), así que el mapa nunca se desincroniza
de la tabla de la aplicación.

Uso dentro de la app:
    from src.boletin.mapa_estaciones import comp_mapa_estaciones
    ...
    comp_mapa_estaciones(pron.pm10, pron.pm25)

Prueba rápida del mapa solo:   python -m src.boletin.mapa_estaciones   ->  http://127.0.0.1:8051
"""
from __future__ import annotations

import math

_NOMBRES = ("ESTILO", "UMBRALES", "CONDICIONES", "clasificar")


def _proto():
    """Módulo del prototipo (import diferido: el prototipo también importa este archivo)."""
    from src.boletin import prototipo

    return prototipo


ESTACIONES_RM = (
    {"id": "la-florida", "nombre": "La Florida (Acreditada)", "comuna": "La Florida", "lat": -33.516630362266, "lon": -70.588123961971, "factor": 0.96},
    {"id": "las-condes", "nombre": "Las Condes (Acreditada)", "comuna": "Las Condes", "lat": -33.37677352033, "lon": -70.523326784061, "factor": 0.82},
    {"id": "parque-ohiggins", "nombre": "Parque O'Higgins", "comuna": "Santiago", "lat": -33.464142, "lon": -70.660797, "factor": 1.04},
    {"id": "pudahuel", "nombre": "Pudahuel (Acreditada)", "comuna": "Pudahuel", "lat": -33.437811379126, "lon": -70.750171233135, "factor": 1.12},
    {"id": "el-bosque", "nombre": "El Bosque (Acreditada)", "comuna": "El Bosque", "lat": -33.549943076417, "lon": -70.676525242141, "factor": 1.02},
    {"id": "cerro-navia", "nombre": "Cerro Navia", "comuna": "Cerro Navia", "lat": -33.433089610143, "lon": -70.732147868717, "factor": 1.15},
    {"id": "puente-alto", "nombre": "Puente Alto", "comuna": "Puente Alto", "lat": -33.591390623022, "lon": -70.594788, "factor": 0.98},
    {"id": "talagante", "nombre": "Talagante", "comuna": "Talagante", "lat": -33.673752071375, "lon": -70.953064737434, "factor": 0.90},
    {"id": "quilicura", "nombre": "Quilicura", "comuna": "Quilicura", "lat": -33.349626928347, "lon": -70.723792612552, "factor": 1.05},
    {"id": "cerrillos-ii", "nombre": "Cerrillos II", "comuna": "Cerrillos", "lat": -33.494627474144, "lon": -70.693298547943, "factor": 1.08},
)


# =====================================================================================
# ICAP
# =====================================================================================
def _icap_contaminante(valor: float, contaminante: str) -> float:
    """ICAP de un contaminante por interpolación lineal entre los puntos de la tabla."""
    puntos = [(0.0, 0.0)] + [(float(getattr(u, contaminante)), float(u.icap)) for u in reversed(_proto().UMBRALES)]
    for (x0, y0), (x1, y1) in zip(puntos, puntos[1:]):
        if valor < x1:
            return y0 + (valor - x0) * (y1 - y0) / (x1 - x0)
    (x0, y0), (x1, y1) = puntos[-2], puntos[-1]
    return y1 + (valor - x1) * (y1 - y0) / (x1 - x0)


def calcular_icap(pm10: float, pm25: float) -> int:
    """ICAP de la estación: el mayor de los dos contaminantes, truncado a entero."""
    return int(math.floor(max(_icap_contaminante(pm10, "pm10"), _icap_contaminante(pm25, "pm25")) + 1e-9))


# =====================================================================================
# DATOS DE LAS ESTACIONES
# =====================================================================================
def _normalizar_clave(texto: str) -> str:
    return "".join(ch for ch in (texto or "").lower().strip() if ch.isalnum())


def _estaciones_reales() -> list[dict]:
    """Estaciones SINCA de la región de «Hoy» con su promedio de 24 h: los mismos datos y la misma regla GEC que
    Inicio, Clima y Aire (src/datos/series.py + src/boletin/gec.py). Solo las que existen; nada se estima."""
    from src.boletin.gec import clasificar, condiciones_24h
    from src.datos.series import DEFAULT_REGION, current_data, latest_rows

    p = _proto()
    df = current_data(DEFAULT_REGION)
    g24 = condiciones_24h(df)
    out = []
    for _, r in latest_rows(df).iterrows():
        if r["estacion"] not in g24.index:
            continue
        m = g24.loc[r["estacion"]]
        pm25, pm10 = float(m["pm25"]), float(m["pm10"])
        _, cond, det = clasificar(pm10, pm25)
        color, texto_color, emoji, _ = p.ESTILO[cond]
        out.append({
            "id": str(r["estacion"]), "nombre": str(r["estacion"]), "comuna": str(r["comuna"]),
            "lat": float(r["lat"]), "lon": float(r["lon"]),
            "pm25": round(pm25, 1) if pm25 == pm25 else None, "pm10": round(pm10, 1) if pm10 == pm10 else None,
            # el ICAP se calcula con el contaminante que la estación sí mide
            "icap": calcular_icap(0.0 if pm10 != pm10 else pm10, 0.0 if pm25 != pm25 else pm25),
            "condicion": cond, "determinante": det, "color": color, "texto_color": texto_color, "emoji": emoji,
            "origen": "medición",
        })
    return out


def resolver_estaciones(pm10_base: float, pm25_base: float, estaciones_payload: list[dict] | None = None) -> list[dict]:
    """Cada estación con sus concentraciones, ICAP, condición y color.

    Modo real: las estaciones medidas (los argumentos de pronóstico no se usan). Simulado: las 10 estaciones fijas
    de la RM, estimadas como factor × pronóstico."""
    from src.datos.series import REAL
    if REAL:
        return _estaciones_reales()
    p = _proto()
    por_clave = {}
    for item in (estaciones_payload or []):
        if isinstance(item, dict):
            clave = _normalizar_clave(str(item.get("id") or item.get("nombre") or item.get("comuna") or ""))
            if clave:
                por_clave[clave] = item

    resultado = []
    for est in ESTACIONES_RM:
        override = (
            por_clave.get(_normalizar_clave(est["id"]))
            or por_clave.get(_normalizar_clave(est["nombre"]))
            or por_clave.get(_normalizar_clave(est["comuna"]))
        )
        if override and "pm25" in override and "pm10" in override:
            pm25 = float(override["pm25"])
            pm10 = float(override["pm10"])
            origen = "medición"
        else:
            f = est["factor"]
            pm25 = round(min(2000.0, max(0.0, pm25_base * f)), 1)
            pm10 = round(max(pm25, min(2000.0, pm10_base * f)), 1)
            origen = "estimado"

        clas = p.clasificar(pm10, pm25)
        color, texto_color, emoji, _ = p.ESTILO[clas.condicion]
        resultado.append({
            **est,
            "pm25": pm25,
            "pm10": pm10,
            "icap": calcular_icap(pm10, pm25),
            "condicion": clas.condicion,
            "determinante": clas.determinante,
            "color": color,
            "texto_color": texto_color,
            "emoji": emoji,
            "origen": origen,
        })
    return resultado


# =====================================================================================
# COMPONENTES
# =====================================================================================
def _filas_umbrales() -> list[tuple[str, str, str, str]]:
    """Filas de la tabla de clasificación, de Bueno a Emergencia, tomadas de UMBRALES."""
    UMBRALES = _proto().UMBRALES
    regular = UMBRALES[-1]
    filas = [("Bueno", f"< {regular.icap}", f"< {regular.pm10:g}", f"< {regular.pm25:g}")]
    filas += [(u.condicion, f"≥ {u.icap}", f"≥ {u.pm10:g}", f"≥ {u.pm25:g}") for u in reversed(UMBRALES)]
    return filas


def comp_leyenda_umbrales(contadas: dict[str, int] | None = None):
    """Leyenda editorial limpia: tabla ICAP / MP10 / MP2,5 con el color real de cada condición."""
    from dash import html

    ESTILO = _proto().ESTILO
    celda = {
        "padding": "6px 10px",
        "borderBottom": "1px solid var(--border, rgba(28, 34, 26, 0.12))",
        "fontSize": "13px",
        "whiteSpace": "nowrap",
        "fontVariantNumeric": "tabular-nums",
    }
    cabeceras = ["Condición", "ICAP", "MP10 · 24 h", "MP2,5 · 24 h"]
    if contadas is not None:
        cabeceras.append("Estaciones")
    filas = []
    for cond, icap, p10, p25 in _filas_umbrales():
        fondo, texto, _, _ = ESTILO[cond]
        celdas = [
            html.Td(
                html.Span(
                    cond,
                    style={
                        "display": "inline-block",
                        "padding": "2px 9px",
                        "borderRadius": "999px",
                        "backgroundColor": fondo,
                        "color": texto,
                        "fontWeight": "700",
                        "fontSize": "12px",
                    },
                ),
                style=celda,
            ),
            html.Td(icap, style=celda),
            html.Td(p10, style=celda),
            html.Td(p25, style=celda),
        ]
        if contadas is not None:
            celdas.append(html.Td(str(contadas.get(cond, 0)), style={**celda, "textAlign": "center"}))
        filas.append(html.Tr(celdas))
    cab = html.Tr(
        [
            html.Th(
                t,
                style={
                    **celda,
                    "textAlign": "left",
                    "backgroundColor": "var(--surface-2, #edeae1)",
                    "fontWeight": "700",
                },
            )
            for t in cabeceras
        ]
    )
    return html.Div([
        html.Div(
            html.Table([html.Thead(cab), html.Tbody(filas)], style={"borderCollapse": "collapse", "width": "100%", "maxWidth": "660px"}),
            style={"overflowX": "auto"},
        ),
        html.P(
            "Umbrales del Plan Operacional GEC 2026 (RM). La condición final corresponde al contaminante más desfavorable.",
            className="bl-note",
            style={"marginTop": "8px"},
        ),
    ])


def figura_mapa(datos: list[dict]):
    """Figura Plotly con fondo carto-positron y un marcador por estación según su condición."""
    import plotly.graph_objects as go

    CONDICIONES, ESTILO = _proto().CONDICIONES, _proto().ESTILO
    fig = go.Figure()

    fig.add_trace(go.Scattermap(
        lat=[d["lat"] for d in datos],
        lon=[d["lon"] for d in datos],
        mode="markers",
        marker={"size": 22, "color": "#1c221a", "opacity": 0.78},
        hoverinfo="skip",
        showlegend=False,
    ))

    for cond in CONDICIONES:
        grupo = [d for d in datos if d["condicion"] == cond]
        if not grupo:
            continue
        color, _, _, _ = ESTILO[cond]
        fig.add_trace(go.Scattermap(
            lat=[d["lat"] for d in grupo],
            lon=[d["lon"] for d in grupo],
            mode="markers+text",
            name=cond,
            text=[f"ICAP {d['icap']}" for d in grupo],
            textposition="top center",
            textfont={"size": 11, "color": "#1c221a"},
            marker={"size": 16, "color": color, "opacity": 1},
            customdata=[
                [d["nombre"], d["comuna"], d["condicion"], d["icap"], d["pm25"], d["pm10"], d["determinante"], d["origen"]]
                for d in grupo
            ],
            hovertemplate=(
                "<b>%{customdata[0]}</b><br>"
                "Comuna: %{customdata[1]}<br>"
                "Condición: <b>%{customdata[2]}</b> · ICAP %{customdata[3]}<br>"
                "MP2,5 (24 h): %{customdata[4]} µg/m³<br>"
                "MP10 (24 h): %{customdata[5]} µg/m³ (– si no lo mide)<br>"
                "Determina: %{customdata[6]} (%{customdata[7]})"
                "<extra></extra>"
            ),
            showlegend=True,
        ))

    fig.update_layout(
        map={"style": "carto-positron", "center": {"lat": -33.48, "lon": -70.68}, "zoom": 9.3},
        margin={"l": 0, "r": 0, "t": 0, "b": 0},
        height=440,
        legend={
            "orientation": "h",
            "yanchor": "bottom",
            "y": 0.015,
            "xanchor": "left",
            "x": 0.015,
            "bgcolor": "rgba(255,255,255,0.92)",
            "bordercolor": "rgba(28,34,26,0.18)",
            "borderwidth": 1,
            "title": {"text": "Condición"},
        },
        uirevision="mapa-estaciones",
    )
    return fig


def comp_mapa_estaciones(pm10_base: float, pm25_base: float, estaciones_payload: list[dict] | None = None):
    """Componente Dash del mapa. Si algo falla, muestra el motivo sin romper toda la vista."""
    from dash import html

    try:
        return _comp_mapa(pm10_base, pm25_base, estaciones_payload)
    except Exception as e:  # noqa: BLE001
        import logging
        logging.getLogger("calidad_aire").exception("No se pudo construir el mapa de estaciones")
        return html.Div(
            [
                html.Div("No se pudo mostrar el mapa de estaciones.", style={"fontWeight": "700"}),
                html.Div(f"{type(e).__name__}: {e}", style={"fontSize": "13px", "marginTop": "4px"}),
            ],
            style={
                "background": "#fdecea",
                "border": "1px solid #f5b5ae",
                "borderRadius": "10px",
                "padding": "12px 14px",
            },
        )


def _comp_mapa(pm10_base: float, pm25_base: float, estaciones_payload: list[dict] | None = None):
    from dash import dcc, html

    CONDICIONES = _proto().CONDICIONES
    datos = resolver_estaciones(pm10_base, pm25_base, estaciones_payload)
    contadas = {c: sum(1 for d in datos if d["condicion"] == c) for c in CONDICIONES}
    hay_estimadas = any(d["origen"] == "estimado" for d in datos)

    celda = {
        "padding": "6px 10px",
        "borderBottom": "1px solid var(--border, rgba(28, 34, 26, 0.12))",
        "fontSize": "13px",
        "whiteSpace": "nowrap",
        "fontVariantNumeric": "tabular-nums",
    }
    filas = []
    for d in sorted(datos, key=lambda x: x["icap"], reverse=True):
        filas.append(html.Tr([
            html.Td(d["nombre"], style=celda),
            html.Td(
                html.Span(
                    d["condicion"],
                    style={
                        "display": "inline-block",
                        "padding": "2px 9px",
                        "borderRadius": "999px",
                        "backgroundColor": d["color"],
                        "color": d["texto_color"],
                        "fontWeight": "700",
                        "fontSize": "12px",
                    },
                ),
                style=celda,
            ),
            html.Td(str(d["icap"]), style={**celda, "textAlign": "right", "fontWeight": "700"}),
            html.Td("–" if d["pm25"] is None else f"{d['pm25']:g}", style={**celda, "textAlign": "right"}),
            html.Td("–" if d["pm10"] is None else f"{d['pm10']:g}", style={**celda, "textAlign": "right"}),
            html.Td(d["determinante"], style=celda),
        ]))
    cab = html.Tr(
        [
            html.Th(
                t,
                style={
                    **celda,
                    "textAlign": "left",
                    "backgroundColor": "var(--surface-2, #edeae1)",
                    "fontWeight": "700",
                },
            )
            for t in ("Estación", "Condición", "ICAP", "MP2,5", "MP10", "Determina")
        ]
    )

    nota = "Valores estimados desde el pronóstico regional. " if hay_estimadas else (
        "Promedio de 24 h de cada estación SINCA (datos preliminares). Solo se muestran estaciones con medición. " if datos else "")
    if not datos:
        nota = "No hay estaciones con datos recientes en esta región. "
    return html.Div(
        className="us-map-card",
        children=[
            html.H3("Estaciones de monitoreo · Región Metropolitana", className="us-section-title", style={"marginBottom": "8px"}),
            dcc.Graph(figure=figura_mapa(datos), config={"displayModeBar": False, "scrollZoom": True}),
            html.P(
                nota + "Mapa © OpenStreetMap. Haz clic en la leyenda para filtrar por condición.",
                className="bl-note",
                style={"margin": "6px 0 10px"},
            ),
            html.Details([
                html.Summary("Escala de clasificación GEC 2026"),
                comp_leyenda_umbrales(contadas),
            ], open=True),
            html.Details([
                html.Summary("Detalle por estación"),
                html.Div(
                    html.Table([html.Thead(cab), html.Tbody(filas)], style={"borderCollapse": "collapse", "width": "100%"}),
                    style={"overflowX": "auto", "marginTop": "6px"},
                ),
            ], style={"marginTop": "8px"}),
        ],
    )


if __name__ == "__main__":
    import os

    from dash import Dash, html

    app = Dash(__name__, title="Mapa de estaciones")
    app.layout = html.Div(
        comp_mapa_estaciones(190, 88),
        style={"maxWidth": "1000px", "margin": "16px auto", "fontFamily": "system-ui, sans-serif"},
    )
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", "8051")), debug=False)
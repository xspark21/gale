"""Mapa OpenStreetMap de las estaciones de monitoreo (Región Metropolitana).

Cada estación se pinta según la condición que le corresponde con la tabla de clasificación:

    Condición       ICAP     MP10 · 24 h   MP2,5 · 24 h
    Bueno           < 100    < 130         < 50
    Regular         ≥ 100    ≥ 130         ≥ 50
    Alerta          ≥ 200    ≥ 180         ≥ 80
    Preemergencia   ≥ 300    ≥ 230         ≥ 110
    Emergencia      ≥ 500    ≥ 330         ≥ 170

La condición final es la más desfavorable de los dos contaminantes (lo resuelve `clasificar`).
Los colores, emojis y umbrales salen del prototipo (ESTILO / UMBRALES), así que el mapa nunca se desincroniza
de la tabla de la aplicación.

Uso dentro de la app (en `construir_vista`, por ejemplo):
    from mapa_estaciones import comp_mapa_estaciones
    ...
    comp_mapa_estaciones(pron.pm10, pron.pm25)

Prueba rápida del mapa solo:   python mapa_estaciones.py   ->  http://127.0.0.1:8051
"""
from __future__ import annotations

import math

_NOMBRES = ("ESTILO", "UMBRALES", "CONDICIONES", "clasificar")


def _proto():
    """Módulo del prototipo, sea cual sea el nombre del archivo.

    Primero se usa el programa que se está ejecutando (así funciona con `python prototipo_calidad_aire0_1.py` o con
    gunicorn, sin cargar el prototipo dos veces); si no, se prueba cualquier `prototipo_calidad_aire*.py` de esta carpeta.
    """
    import glob
    import importlib
    import os
    import sys

    principal = sys.modules.get("__main__")
    if principal is not None and all(hasattr(principal, n) for n in _NOMBRES):
        return principal
    for ruta in sorted(glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), "prototipo_calidad_aire*.py"))):
        nombre = os.path.splitext(os.path.basename(ruta))[0]
        mod = sys.modules.get(nombre)
        if mod is None:
            try:
                mod = importlib.import_module(nombre)
            except ImportError:
                continue
        if all(hasattr(mod, n) for n in _NOMBRES):
            return mod
    raise ImportError("No encuentro el prototipo (prototipo_calidad_aire*.py) junto a mapa_estaciones.py.")


# Estaciones de la Región Metropolitana.
# `factor` solo se usa cuando no llegan mediciones reales: escala el pronóstico regional para cada estación.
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
    """ICAP de un contaminante por interpolación lineal entre los puntos de la tabla (0→0, y cada umbral→su ICAP).

    Los cuatro umbrales de la tabla caen sobre rectas (MP10: 2 puntos de ICAP por µg/m³; MP2,5: 3,33), así que la
    interpolación reproduce exactamente los valores de la tabla (130→100, 180→200, 230→300, 330→500, etc.).
    Sobre el último umbral se prolonga la última pendiente.
    """
    puntos = [(0.0, 0.0)] + [(float(getattr(u, contaminante)), float(u.icap)) for u in reversed(_proto().UMBRALES)]
    for (x0, y0), (x1, y1) in zip(puntos, puntos[1:]):
        if valor < x1:
            return y0 + (valor - x0) * (y1 - y0) / (x1 - x0)
    (x0, y0), (x1, y1) = puntos[-2], puntos[-1]
    return y1 + (valor - x1) * (y1 - y0) / (x1 - x0)


def calcular_icap(pm10: float, pm25: float) -> int:
    """ICAP de la estación: el mayor de los dos contaminantes, truncado a entero (así ICAP ≥ 100 ⇔ Regular o peor)."""
    return int(math.floor(max(_icap_contaminante(pm10, "pm10"), _icap_contaminante(pm25, "pm25")) + 1e-9))


# =====================================================================================
# DATOS DE LAS ESTACIONES
# =====================================================================================
def _normalizar_clave(texto: str) -> str:
    return "".join(ch for ch in (texto or "").lower().strip() if ch.isalnum())


def resolver_estaciones(pm10_base: float, pm25_base: float, estaciones_payload: list[dict] | None = None) -> list[dict]:
    """Cada estación con sus concentraciones, ICAP, condición y color.

    Si `estaciones_payload` trae pm10 y pm25 para una estación (se busca por id, nombre o comuna) se usan esos valores
    ("medición"); si no, se estiman escalando el pronóstico regional con el factor de la estación ("estimado").
    """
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
    """Leyenda: tabla ICAP / MP10 / MP2,5 con el color de cada condición (y cuántas estaciones hay en cada una)."""
    from dash import html

    ESTILO = _proto().ESTILO
    celda = {"padding": "5px 10px", "borderBottom": "1px solid #e4e4e4", "fontSize": "13px", "whiteSpace": "nowrap"}
    cabeceras = ["Condición", "ICAP", "MP10 · 24 h [µg/m³]", "MP2,5 · 24 h [µg/m³]"]
    if contadas is not None:
        cabeceras.append("Estaciones")
    filas = []
    for cond, icap, p10, p25 in _filas_umbrales():
        fondo, texto, emoji, _ = ESTILO[cond]
        celdas = [
            html.Td(f"{emoji} {cond}", style={**celda, "background": fondo, "color": texto, "fontWeight": "700"}),
            html.Td(icap, style=celda), html.Td(p10, style=celda), html.Td(p25, style=celda),
        ]
        if contadas is not None:
            celdas.append(html.Td(str(contadas.get(cond, 0)), style={**celda, "textAlign": "center"}))
        filas.append(html.Tr(celdas))
    cab = html.Tr([html.Th(t, style={**celda, "textAlign": "left", "background": "#f0f0f0"}) for t in cabeceras])
    return html.Div([
        html.Div(html.Table([html.Thead(cab), html.Tbody(filas)],
                            style={"borderCollapse": "collapse", "width": "100%", "maxWidth": "680px"}),
                 style={"overflowX": "auto"}),
        html.P("Cada contaminante alcanza la condición cuyo umbral iguala o supera; la condición final es la más desfavorable "
               "de los dos. Los umbrales de Alerta, Preemergencia y Emergencia coinciden con el Cuadro 1 del Plan Operacional "
               "GEC 2026 de la RM. El ICAP de cada estación se interpola linealmente entre los puntos de esta tabla "
               "y se toma el mayor de los dos contaminantes.",
               style={"fontSize": "12px", "color": "#555", "margin": "8px 0 0 0"}),
    ])


def figura_mapa(datos: list[dict]):
    """Figura Plotly con fondo OpenStreetMap y un marcador por estación, coloreado según su condición."""
    import plotly.graph_objects as go

    CONDICIONES, ESTILO = _proto().CONDICIONES, _proto().ESTILO
    fig = go.Figure()

    # Contorno oscuro bajo cada punto: el amarillo/verde claro se pierde sobre el mapa sin él.
    fig.add_trace(go.Scattermap(
        lat=[d["lat"] for d in datos], lon=[d["lon"] for d in datos], mode="markers",
        marker={"size": 24, "color": "#222222", "opacity": 0.85},
        hoverinfo="skip", showlegend=False,
    ))

    # Una traza por condición: así la leyenda interactiva del gráfico filtra por condición con un clic.
    for cond in CONDICIONES:
        grupo = [d for d in datos if d["condicion"] == cond]
        if not grupo:
            continue
        color, _, emoji, _ = ESTILO[cond]
        fig.add_trace(go.Scattermap(
            lat=[d["lat"] for d in grupo],
            lon=[d["lon"] for d in grupo],
            mode="markers+text",
            name=f"{emoji} {cond}",
            text=[f"ICAP {d['icap']}" for d in grupo],
            textposition="top center",
            textfont={"size": 12, "color": "#111111"},
            marker={"size": 18, "color": color, "opacity": 1},
            customdata=[[d["nombre"], d["comuna"], d["condicion"], d["icap"], d["pm25"], d["pm10"], d["determinante"], d["origen"]]
                        for d in grupo],
            hovertemplate=(
                "<b>%{customdata[0]}</b><br>"
                "Comuna: %{customdata[1]}<br>"
                "Condición: <b>%{customdata[2]}</b> · ICAP %{customdata[3]}<br>"
                "MP2,5 (24 h): %{customdata[4]} µg/m³<br>"
                "MP10 (24 h): %{customdata[5]} µg/m³<br>"
                "Determina: %{customdata[6]} (%{customdata[7]})"
                "<extra></extra>"
            ),
            showlegend=True,
        ))

    fig.update_layout(
        map={"style": "open-street-map", "center": {"lat": -33.47, "lon": -70.67}, "zoom": 9.4},
        margin={"l": 0, "r": 0, "t": 0, "b": 0},
        height=480,
        legend={"orientation": "h", "yanchor": "bottom", "y": 0.01, "xanchor": "left", "x": 0.01,
                "bgcolor": "rgba(255,255,255,0.88)", "bordercolor": "#cccccc", "borderwidth": 1,
                "title": {"text": "Condición"}},
        uirevision="mapa-estaciones",  # conserva zoom y posición cuando la vista se refresca
    )
    return fig


def comp_mapa_estaciones(pm10_base: float, pm25_base: float, estaciones_payload: list[dict] | None = None):
    """Componente Dash del mapa. Si algo falla, muestra el motivo en una tarjeta en vez de romper toda la vista."""
    from dash import html

    try:
        return _comp_mapa(pm10_base, pm25_base, estaciones_payload)
    except Exception as e:  # noqa: BLE001 - la vista principal no debe caerse por el mapa
        import logging
        logging.getLogger("calidad_aire").exception("No se pudo construir el mapa de estaciones")
        return html.Div([html.Div("⚠️ No se pudo mostrar el mapa de estaciones.", style={"fontWeight": "700"}),
                         html.Div(f"{type(e).__name__}: {e}", style={"fontSize": "13px", "marginTop": "4px"})],
                        style={"background": "#fdecea", "border": "1px solid #f5b5ae", "borderRadius": "8px", "padding": "12px 14px"})


def _comp_mapa(pm10_base: float, pm25_base: float, estaciones_payload: list[dict] | None = None):
    from dash import dcc, html

    CONDICIONES = _proto().CONDICIONES
    datos = resolver_estaciones(pm10_base, pm25_base, estaciones_payload)
    contadas = {c: sum(1 for d in datos if d["condicion"] == c) for c in CONDICIONES}
    hay_estimadas = any(d["origen"] == "estimado" for d in datos)

    celda = {"padding": "5px 10px", "borderBottom": "1px solid #e4e4e4", "fontSize": "13px", "whiteSpace": "nowrap"}
    filas = []
    for d in sorted(datos, key=lambda x: x["icap"], reverse=True):
        filas.append(html.Tr([
            html.Td(d["nombre"], style=celda),
            html.Td(f"{d['emoji']} {d['condicion']}", style={**celda, "background": d["color"], "color": d["texto_color"], "fontWeight": "700"}),
            html.Td(str(d["icap"]), style={**celda, "textAlign": "right", "fontWeight": "700"}),
            html.Td(f"{d['pm25']:g}", style={**celda, "textAlign": "right"}),
            html.Td(f"{d['pm10']:g}", style={**celda, "textAlign": "right"}),
            html.Td(d["determinante"], style=celda),
        ]))
    cab = html.Tr([html.Th(t, style={**celda, "textAlign": "left", "background": "#f0f0f0"})
                   for t in ("Estación", "Condición", "ICAP", "MP2,5", "MP10", "Determina")])

    nota = ("Valores estimados a partir del pronóstico regional (no son mediciones de cada estación). "
            if hay_estimadas else "")
    return html.Div([
        html.H3("Estaciones de monitoreo · Región Metropolitana", style={"margin": "0 0 8px 0", "fontSize": "18px"}),
        dcc.Graph(figure=figura_mapa(datos), config={"displayModeBar": True, "scrollZoom": True}),
        html.Div(nota + "Mapa © colaboradores de OpenStreetMap. Haz clic en la leyenda del mapa para ocultar o mostrar una condición.",
                 style={"fontSize": "12px", "color": "#555", "margin": "4px 0 10px 0"}),
        html.Details([
            html.Summary("Leyenda: ¿cómo se clasifica?", style={"cursor": "pointer", "fontWeight": "600", "fontSize": "14px", "margin": "6px 0"}),
            comp_leyenda_umbrales(contadas),
        ], open=True),
        html.Details([
            html.Summary("Detalle por estación", style={"cursor": "pointer", "fontWeight": "600", "fontSize": "14px", "margin": "10px 0 6px"}),
            html.Div(html.Table([html.Thead(cab), html.Tbody(filas)], style={"borderCollapse": "collapse", "width": "100%"}),
                     style={"overflowX": "auto"}),
        ]),
    ], style={"border": "1px solid #dcdcdc", "borderRadius": "10px", "padding": "14px 16px", "background": "#ffffff"})


if __name__ == "__main__":  # vista previa del mapa solo, con un pronóstico de ejemplo
    import os

    from dash import Dash, html

    app = Dash(__name__, title="Mapa de estaciones")
    app.layout = html.Div(comp_mapa_estaciones(190, 88),
                          style={"maxWidth": "1000px", "margin": "16px auto", "fontFamily": "system-ui, sans-serif"})
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", "8051")), debug=False)

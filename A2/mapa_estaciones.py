from __future__ import annotations

import plotly.graph_objects as go

from prototipo_calidad_aire_2 import ESTILO, clasificar

# Estaciones obtenidas de la tabla adjunta (Región Metropolitana)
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


def _normalizar_clave(texto: str) -> str:
    return "".join(ch for ch in (texto or "").lower().strip() if ch.isalnum())


def resolver_estaciones(pm10_base: float, pm25_base: float, estaciones_payload: list[dict] | None = None) -> list[dict]:
    """Devuelve cada estación con sus valores, clasificación y color según la tabla ICA/ICAP."""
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
        else:
            f = est["factor"]
            pm25 = round(min(2000.0, max(0.0, pm25_base * f)), 1)
            pm10 = round(max(pm25, min(2000.0, pm10_base * f)), 1)

        clas = clasificar(pm10, pm25)
        color, texto_color, emoji, _ = ESTILO[clas.condicion]
        resultado.append({
            **est,
            "pm25": pm25,
            "pm10": pm10,
            "condicion": clas.condicion,
            "determinante": clas.determinante,
            "color": color,
            "texto_color": texto_color,
            "emoji": emoji,
        })
    return resultado


def comp_mapa_estaciones(pm10_base: float, pm25_base: float, estaciones_payload: list[dict] | None = None):
    """Componente Dash con mapa OpenStreetMap y marcadores coloreados según condición."""
    from dash import dcc, html

    datos = resolver_estaciones(pm10_base, pm25_base, estaciones_payload)
    fig = go.Figure()

    for d in datos:
        fig.add_trace(go.Scattermap(
            lat=[d["lat"]],
            lon=[d["lon"]],
            mode="markers+text",
            name=d["nombre"],
            text=[f"{d['emoji']} {d['pm25']:g}"],
            textposition="top center",
            marker={"size": 16, "color": d["color"], "opacity": 0.95},
            customdata=[[d["nombre"], d["comuna"], d["condicion"], d["pm25"], d["pm10"], d["determinante"]]],
            hovertemplate=(
                "<b>%{customdata[0]}</b><br>"
                "Comuna: %{customdata[1]}<br>"
                "Condición: <b>%{customdata[2]}</b> (det: %{customdata[5]})<br>"
                "MP2,5 (24 h): %{customdata[3]} µg/m³<br>"
                "MP10 (24 h): %{customdata[4]} µg/m³"
                "<extra></extra>"
            ),
            showlegend=False,
        ))

    fig.update_layout(
        map={
            "style": "open-street-map",
            "center": {"lat": -33.48, "lon": -70.68},
            "zoom": 9.4,
        },
        margin={"l": 0, "r": 0, "t": 0, "b": 0},
        height=430,
    )

    leyenda = html.Div([
        html.Span(f"{ESTILO[c][2]} {c}", style={
            "background": ESTILO[c][0],
            "color": ESTILO[c][1],
            "padding": "3px 10px",
            "borderRadius": "999px",
            "fontSize": "12px",
            "fontWeight": "600",
        })
        for c in ("Bueno", "Regular", "Alerta", "Preemergencia", "Emergencia")
    ], style={"display": "flex", "gap": "6px", "flexWrap": "wrap", "marginBottom": "10px"})

    return html.Div([
        html.H3("Estaciones de monitoreo · Región Metropolitana", style={"margin": "0 0 8px 0", "fontSize": "18px"}),
        leyenda,
        dcc.Graph(figure=fig, config={"displayModeBar": True, "scrollZoom": True}),
    ], style={"border": "1px solid #dcdcdc", "borderRadius": "10px", "padding": "14px 16px", "background": "#ffffff"})

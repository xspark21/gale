from __future__ import annotations

import pandas as pd
from dash import html

from src.datos.geo import haversine_km
from src.dominio import comuna, estacion
from src.dominio.escalas import comparar
from src.ui.components import num
from src.ui.escalas import comp_escalas, leer
from src.ui.iconos import boton, icono

ESTADOS = {"al día": "Al día", "atrasada": "Atrasada", "sin datos": "Sin datos en 24 h"}
CLASE_ESTADO = {"al día": "al-dia", "atrasada": "atrasada", "sin datos": "sin-datos"}


def _accion(texto: str, ico: str, accion: str, **datos) -> html.Button:
    return html.Button([icono(ico), texto], className="accion", type="button",
                       **{"data-accion": accion, **{f"data-{k}": v for k, v in datos.items()}})


def _tira(var: str, nombre: str, celdas: list[bool], horas: list) -> html.Div:
    return html.Div([
        html.Span(nombre, className="tira-k"),
        html.Span([html.I(className="on" if c else "", title=f"{h:%H:%M} · {'llegó' if c else 'sin dato'}")
                   for c, h in zip(celdas, horas)], className="tira"),
        html.Span(f"{sum(celdas)}/{len(celdas)}", className="tira-n"),
    ], className="tira-fila", **{"data-var": var})


def ficha_estacion(nombre: str, comuna_ref: str | None = None, escala: str | None = None) -> list:
    t = estacion.transmision(nombre)
    if t is None:
        return [html.P("No encontramos esa estación.", className="bl-note")]
    fila = comuna.estaciones_region(t.region)
    fila = fila[fila["estacion"] == nombre] if not fila.empty else fila
    r = fila.iloc[0] if not fila.empty else None

    hasta = estacion.red_hasta()
    estado = html.Div([
        html.Span([html.Span(className=f"punto-tx is-{CLASE_ESTADO[t.estado]}"), ESTADOS[t.estado]],
                  className="ficha-estado"),
        html.Span(f"Último dato {t.ultimo:%d/%m %H:%M} · {estacion.hace(t.ultimo)}", className="ficha-cuando")
        if t.ultimo else None,
    ], className="ficha-linea")
    aviso_red = None
    if hasta and (pd.Timestamp.now(tz=hasta.tzinfo) - pd.Timestamp(hasta)).total_seconds() > 3 * 3600:
        aviso_red = html.P(f"Toda la red SINCA llega hasta las {hasta:%H:%M}: lo que falta después aún no se publica "
                           "o no se ha descargado.", className="bl-note")

    aire = []
    if r is not None and isinstance(r.cond, str):
        esc = comparar(r.pm25_24, r.pm10_24, r.o3)
        lec = leer(r.cond, esc, escala)
        aire = [html.Div([html.Span(className=f"punto-cond {lec.clase}"),
                          html.Span(f"{lec.nombre} · {lec.detalle}")], className="ficha-linea"),
                comp_escalas(r.cond, esc),
                html.Div([html.Span(f"{k} {num(v, d)} {u}") for k, v, d, u in (
                    ("MP2,5", r.pm25_24, 0, "µg/m³"), ("MP10", r.pm10_24, 0, "µg/m³"), ("O₃", r.o3, 0, "ppb"),
                    ("NO₂", r.no2, 0, "ppb")) if pd.notna(v)], className="ficha-cifras")]

    mide = [n for v, n in estacion.VARIABLES if v in t.tiras]
    tiras = [_tira(v, n, t.tiras[v], t.horas) for v, n in estacion.VARIABLES if v in t.tiras]
    no_mide = [n for v, n in estacion.VARIABLES if v not in t.tiras]

    lugar = [f"{t.lat:.4f}, {t.lon:.4f}"]
    ref = comuna.buscar(comuna_ref) if comuna_ref else None
    if ref is not None:
        km = float(haversine_km(ref.lat, ref.lon, t.lat, t.lon))
        lugar.append(f" · a {km:.1f} km del centro de {ref.nombre}")
    osm = f"https://www.openstreetmap.org/?mlat={t.lat:.5f}&mlon={t.lon:.5f}#map=15/{t.lat:.5f}/{t.lon:.5f}"

    return [
        html.Div([
            html.Div([icono("estacion", "ficha-ico"),
                      html.Div([html.H3(nombre, className="ficha-titulo"),
                                html.P(f"Estación SINCA · {t.comuna}", className="ficha-sub")])], className="ficha-nombre"),
            boton("cerrar", "Cerrar (Esc)", "ficha-cerrar", **{"data-accion": "cerrar-ficha"}),
        ], className="ficha-cab"),
        estado,
        aviso_red,
        *aire,
        html.Div([
            html.Div(["Transmisión · últimas 24 h", html.Span(f"{t.horas[0]:%H:%M} → {t.horas[-1]:%H:%M}")],
                     className="ficha-sec"),
            *tiras,
            html.P(f"No mide {', '.join(no_mide)}." if no_mide else "Mide todo lo que mostramos.", className="bl-note"),
        ], className="ficha-bloque", title=f"Mide: {', '.join(mide)}"),
        html.Div([
            html.Div("Ubicación", className="ficha-sec"),
            html.P(lugar, className="ficha-lugar"),
            html.Div([
                _accion("Centrar", "centrar", "centrar", lat=f"{t.lat:.5f}", lon=f"{t.lon:.5f}"),
                _accion("Copiar coordenadas", "copiar", "copiar", valor=f"{t.lat:.5f}, {t.lon:.5f}"),
                html.A([icono("externo"), "OpenStreetMap"], href=osm, target="_blank", rel="noopener", className="accion"),
                _accion(f"Seguir {t.comuna}", "pin", "seguir", comuna=t.comuna) if comuna.buscar(t.comuna) else None,
            ], className="ficha-acciones"),
        ], className="ficha-bloque"),
    ]

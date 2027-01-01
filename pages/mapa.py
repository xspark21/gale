from __future__ import annotations

import logging

import dash
import pandas as pd
from dash import Input, Output, State, callback, clientside_callback, ctx, dcc, html, no_update

from src.datos import series
from src.dominio import clima_comunal, comuna, estacion, gases
from src.dominio.escalas import comparar
from src.dominio.gec import condiciones_24h, ranking
from src.dominio.lugares import PAIS
from src.ui import estado as ui
from src.ui.components import num, table
from src.ui.escalas import leer, texto_epa, texto_oms
from src.ui.ficha import CLASE_ESTADO, ESTADOS
from src.ui.iconos import icono
from src.ui.visor import agarre, registrar, visor

log = logging.getLogger(__name__)

dash.register_page(__name__, path="/mapa", name="Mapa", title="Gale · Mapa de la región", order=1,
                   redirect_from=["/clima", "/aire"])


def layout(**_) -> html.Div:
    return html.Div(className="app-mapa mapa", **{"data-pagina": "mapa"}, children=[
        dcc.Store(id="mapa-sel"),
        html.Div(className="lateral", children=[html.Aside(className="lado", children=[
            agarre(),
            html.Div([html.P("Explorar la región", className="bl-kicker"), html.H1(id="mapa-titulo", className="lado-titulo")],
                     className="lado-cab-texto", **{"data-asomo": ""}),
            html.Div(id="mapa-detalle", className="mapa-detalle"),
            html.Section([html.H3(id="mapa-estaciones-titulo", className="grupo-titulo"), html.Div(id="mapa-estaciones")]),
            html.Details([html.Summary([html.Span("Ranking técnico de estaciones")], className="sec-cab"),
                          html.Div(id="mapa-tecnico", className="sec-cuerpo")], className="sec"),
        ])]),
        html.Section(className="mapa-area", children=[
            visor("mapa", "Clic: ver la comuna · clic en una estación: su ficha · clic derecho: más opciones"),
        ]),
    ])


dibujar = registrar("mapa", Input("mapa-sel", "data"), State("mapa-sel", "data"))["dibujar"]

clientside_callback(
    "function(r, nombres) { return (nombres || {})[r] || r || ''; }",
    Output("mapa-titulo", "children"),
    Input("mapa-region", "data"),
    State("mapa-regiones", "data"),
)

clientside_callback(
    """
    function(global, actual) {
        return actual ? window.dash_clientside.no_update : global;
    }
    """,
    Output("mapa-region", "data"),
    Input("region", "data"),
    State("mapa-region", "data"),
)


@callback(
    Output("mapa-sel", "data"),
    Output("mapa-region", "data", allow_duplicate=True),
    Input("mapa-region", "data"),
    Input("mapa-punto", "data"),
    State("mapa-sel", "data"),
    State("comuna", "data"),
    prevent_initial_call=True,
)
def seleccionar(region, punto, sel, mia):
    if ctx.triggered_id == "mapa-punto":
        nombre = comuna.en_punto(punto["lat"], punto["lon"]) if punto else None
        if not nombre:
            return no_update, no_update
        nueva = comuna.region_mapa(comuna.buscar(nombre).region)
        return nombre, (nueva if nueva != region else no_update)
    if not region:
        return no_update, no_update
    de_region = list(clima_comunal.comunas_de(region)["comuna"])
    for candidata in (sel, mia):
        if candidata in de_region:
            return (candidata if candidata != sel else no_update), no_update
    if region in series.regiones():
        return comuna.de_estacion(region, series.default_station_for(region)), no_update
    return (de_region[0] if de_region else None), no_update


@callback(
    Output("mapa-detalle", "children"),
    Input("mapa-sel", "data"),
    Input("data-key", "data"),
    State("comuna", "data"),
    Input("escala", "data"),
)
def detalle(sel, _, mia, escala=None):
    if not sel:
        return ""
    try:
        e = comuna.estado(sel)
    except Exception:
        log.exception("Detalle del mapa falló (comuna=%s)", sel)
        return html.P("No pudimos calcular esta comuna.", className="bl-note")
    propia = sel == mia
    return [
        *ui.resumen_corto(e, escala),
        html.P(ui.fuente(e), className="lado-fuente"),
        ui.proximos(e, escala),
        html.Div([
            html.Button([icono("pin"), "Es tu comuna" if propia else "Seguir esta comuna"], id="mapa-usar",
                        className="accion" + (" is-on" if propia else ""), n_clicks=0, type="button", disabled=propia),
            dcc.Link([icono("flecha", style={"transform": "rotate(90deg)"}), "Ver en Inicio"], href="/", className="accion"),
        ], className="ficha-acciones"),
    ]


@callback(
    Output("comuna", "data", allow_duplicate=True),
    Input("mapa-usar", "n_clicks"),
    State("mapa-sel", "data"),
    prevent_initial_call=True,
)
def usar(n, sel):
    return sel if n and sel else no_update


@callback(
    Output("mapa-estaciones-titulo", "children"),
    Output("mapa-estaciones", "children"),
    Input("mapa-region", "data"),
    Input("data-key", "data"),
    Input("escala", "data"),
)
def estaciones(region, _, escala=None):
    red = estacion.red()
    if region != PAIS:
        red = red[red["region"] == region] if region and not red.empty else red.iloc[0:0]
    if red.empty:
        return "Estaciones", html.P("Esta región no tiene estaciones SINCA: el aire que ves es una estimación del "
                                    "modelo CAMS.", className="bl-note")
    cond = comuna.estaciones_region(region)
    lecturas = {r.estacion: leer(r.cond, comparar(r.pm25_24, r.pm10_24, r.o3), escala)
                for r in cond.itertuples() if isinstance(r.cond, str)}
    orden = {"sin datos": 0, "atrasada": 1, "al día": 2}
    red = red.assign(o=red["estado"].map(orden)).sort_values(["o", "estacion"])
    filas = []
    for r in red.itertuples():
        lec = lecturas.get(r.estacion)
        filas.append(html.Button([
            html.Span(className=f"punto-tx is-{CLASE_ESTADO[r.estado]}", title=ESTADOS[r.estado]),
            html.Span([html.Span(r.estacion, className="fe-nombre"), html.Span(r.comuna, className="fe-comuna")],
                      className="fe-txt"),
            html.Span([html.Span(className=f"punto-cond {lec.clase}"), lec.nombre] if lec
                      else "sin MP2,5", className="fe-cond"),
            html.Span(f"{estacion.a_local(r.ultimo):%H:%M}" if pd.notna(r.ultimo) else "sin datos", className="fe-hace",
                      title=f"Último dato {estacion.hace(estacion.a_local(r.ultimo))}" if pd.notna(r.ultimo) else None),
        ], className="fila-estacion", type="button", **{"data-accion": "estacion", "data-estacion": r.estacion}))
    al_dia = int((red["estado"] == "al día").sum())
    return f"Estaciones · {al_dia} de {len(red)} al día", html.Div(filas, className="lista-estaciones")


@callback(
    Output("mapa-tecnico", "children"),
    Input("mapa-region", "data"),
    Input("data-key", "data"),
)
def tecnico(region, _):
    df = comuna.mediciones(region) if region else None
    if df is None or df.empty:
        return ui.vacio_region()
    latest = series.latest_rows(df)
    tab = ranking(latest.drop(columns=["o3", "no2"]), condiciones_24h(df)).merge(
        gases.recientes(df)[["estacion", "o3", "no2"]], on="estacion")
    esc = [comparar(a, b, c) for a, b, c in zip(tab["pm25_24"], tab["pm10_24"], tab["o3"])]
    filas = [[r["estacion"], r["cond"], texto_oms(x), texto_epa(x), num(r["pm25_24"], 0), num(r["pm10_24"], 0),
              num(r["o3"], 0), num(r["no2"], 0), num(r["temp"], 1)] for (_, r), x in zip(tab.iterrows(), esc)]
    return [
        html.P("Ordenadas por condición GEC (Chile). MP en µg/m³ (promedio 24 h); O₃ y NO₂ en ppb (promedio 8 h); temperatura del "
               "modelo Open-Meteo a la hora de la última medición. El aire es de SINCA, datos preliminares.", className="bl-note"),
        table(["Estación", "Chile (GEC)", "OMS", "EE. UU. (EPA)", "MP2,5", "MP10", "O₃", "NO₂", "Temp. °C"], filas),
    ]

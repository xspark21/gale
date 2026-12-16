from __future__ import annotations

import logging

import dash
import plotly.graph_objects as go
from dash import Input, Output, callback, dcc, html

from src.datos.series import DEFAULT_REGION, current_data, default_station_for, latest_rows
from src.dominio.condicion import comunas_limpias, condicion_de_region
from src.dominio.gec import condiciones_24h
from src.ui.boletin import comp_error, construir_vista
from src.ui.choropleth import choropleth_figure
from src.ui.components import panel
from src.ui.mascota import comp_mascota_reactiva
from src.ui.modo import normalizar

log = logging.getLogger(__name__)

dash.register_page(__name__, path="/hoy", name="Hoy", title="Red de monitoreo · Hoy", order=1)

layout = html.Div(
    id="hoy-root",
    className="bl us-page",
    children=[
        html.Header([
            html.Div([
                html.P(id="hoy-page-kicker", children="Hoy", className="bl-kicker"),
                html.H1("Calidad del aire", className="bl-brand"),
            ]),
            html.Div(id="hoy-page-mascot"),
        ], className="bl-top"),
        html.Div(id="hoy-page-vigencia"),
        html.Main([
            html.Div(id="hoy-page-vista"),
            html.Div(
                panel(
                    "Mapa de estaciones",
                    dcc.Loading(dcc.Graph(id="hoy-page-mapa", config={"displayModeBar": False, "responsive": True},
                                          style={"height": "450px", "width": "100%"}), type="circle"),
                    sub="Color: condición GEC (promedio 24 h)",
                    cls="grow",
                ),
                style={"marginTop": "20px"},
            ),
        ]),
    ],
)


@callback(
    Output("hoy-page-kicker", "children"),
    Input("region-select", "value"),
    Input("meta-stamp", "data"),
)
def _kicker(region, stamp):
    base = f"Hoy · {region or DEFAULT_REGION}"
    return f"{base} · {stamp}" if stamp else base


@callback(
    Output("hoy-page-vigencia", "children"),
    Output("hoy-page-vista", "children"),
    Output("hoy-page-mascot", "children"),
    Output("hoy-page-mapa", "figure"),
    Input("data-key", "data"),
    Input("region-select", "value"),
    Input("station", "data"),
    Input("modo", "data"),
    Input("theme", "data"),
)
def update_hoy(_, region, station, modo, theme):
    region = region or DEFAULT_REGION
    try:
        dia = condicion_de_region(region, station)
        df = current_data(region)
        sel = station or default_station_for(region)
        fig = choropleth_figure(latest_rows(df), theme or "light", sel, {"station": sel}, region, condiciones_24h(df))
        fig.update_layout(autosize=True, margin={"r": 0, "t": 0, "l": 0, "b": 0})
        vigencia, cuerpo = construir_vista(dia, normalizar(modo), comunas_limpias(region))
    except Exception:
        log.exception("update_hoy falló (region=%s, station=%s)", region, station)
        return "", comp_error("No pudimos calcular la condición de esta región."), comp_mascota_reactiva("Regular"), go.Figure()
    mascota = comp_mascota_reactiva(dia.clas.condicion, llueve=dia.meteo.lluvia_mm >= 1,
                                    humedad=dia.meteo.humedad, viento_ms=dia.meteo.viento_ms)
    return vigencia, cuerpo, mascota, fig

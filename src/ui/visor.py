from __future__ import annotations

from dash import ALL, ClientsideFunction, Input, Output, State, callback, clientside_callback, ctx, dcc, html, no_update

from src.dominio import comuna
from src.dominio.lugares import PAIS
from src.ui.components import GRAPH_CONFIG
from src.ui.ficha import ficha_estacion
from src.ui.iconos import boton, icono
from src.ui.mapas import botones_capa, de_capa
from src.ui.tarjetas import banco


def agarre() -> html.Button:
    return html.Button(className="agarre", type="button", title="Subir o bajar el panel",
                       **{"aria-label": "Subir o bajar el panel"})


def boton_lado() -> html.Button:
    return boton("panel", "Ocultar o mostrar el panel (P)", "lado-alternar", **{"data-lado": "alternar"})


def visor(p: str, ayuda: str) -> html.Div:
    regiones = [(PAIS, "Todo Chile"), *comuna.regiones_mapa()]
    return html.Div(id=f"{p}-visor", className="visor", **{"data-visor": p}, children=[
        dcc.Store(id=f"{p}-capa", data="temp"),
        dcc.Store(id=f"{p}-region"),
        dcc.Store(id=f"{p}-regiones", data=dict(regiones)),
        dcc.Store(id=f"{p}-punto"),
        dcc.Store(id=f"{p}-estacion"),
        dcc.Store(id=f"{p}-marcada"),
        dcc.Graph(id=f"{p}-fig", config=GRAPH_CONFIG, className="visor-graph",
                  style={"position": "absolute", "inset": 0, "height": "100%", "width": "100%"}),
        html.Div([
            html.Details([
                html.Summary([icono("mapa"), html.Span(id=f"{p}-region-nombre"), icono("chevron", "chev")],
                             className="menu-boton", title="Cambiar de región (R)"),
                html.Div([html.Button(nombre, className="menu-item", type="button",
                                      **{"data-accion": "region", "data-region": rid}) for rid, nombre in regiones],
                         className="menu-lista", role="menu"),
            ], className="menu menu-region"),
            botones_capa(f"{p}-capa-btn"),
        ], className="visor-sup"),
        html.Div([
            boton_lado(),
            boton("maximizar", "Pantalla completa (F)", "visor-full", **{"data-accion": "full"}),
            boton("chile", "Ver todo Chile o volver a la región (N)", "ver-pais", **{"data-accion": "pais"}),
            boton("centrar", "Volver a la comuna (C)", **{"data-accion": "centrar-sel"}),
            boton("teclado", "Atajos de teclado (?)", **{"data-accion": "atajos"}),
        ], className="visor-ctrl"),
        html.Div(id=f"{p}-leyenda", className="visor-ley"),
        html.P(ayuda, className="visor-ayuda"),
        html.Aside(id=f"{p}-ficha", className="visor-ficha", hidden=True, **{"aria-live": "polite"}),
        html.Div(id=f"{p}-tarjetas", className="tip-bank", hidden=True),
    ])


def registrar(p: str, seleccion: Input, referencia: State):
    """Callbacks comunes del visor `p`; `seleccion` es lo que se marca en el mapa."""

    @callback(
        Output(f"{p}-capa", "data"),
        Output({"type": f"{p}-capa-btn", "id": ALL}, "className"),
        Input({"type": f"{p}-capa-btn", "id": ALL}, "n_clicks"),
    )
    def elegir_capa(_):
        capa = ctx.triggered_id["id"] if isinstance(ctx.triggered_id, dict) else "temp"
        return capa, ["seg on" if o["id"]["id"] == capa else "seg" for o in ctx.outputs_list[1]]

    @callback(
        Output(f"{p}-fig", "figure"),
        Output(f"{p}-leyenda", "children"),
        Input(f"{p}-region", "data"),
        Input(f"{p}-capa", "data"),
        Input("theme", "data"),
        Input("data-key", "data"),
        Input("escala", "data"),
        Input("estilo", "data"),
    )
    def dibujar(region, capa, theme, _, escala=None, estilo=None):
        # solo la capa «Aire» usa la escala, y el ozono no cambia de color: redibujar sería un parpadeo sin cambio
        if (escala and capa != "gec" and ctx.triggered_id == "escala") or (
                estilo and capa == "o3" and ctx.triggered_id == "estilo"):
            return no_update, no_update
        return de_capa(region, capa, theme, escala, estilo)

    clientside_callback(
        ClientsideFunction("gale", "resaltar"),
        Output(f"{p}-marcada", "data"),
        seleccion,
        State(f"{p}-fig", "id"),
    )

    clientside_callback(
        "function(region, nombres) { return (nombres || {})[region] || region || ''; }",
        Output(f"{p}-region-nombre", "children"),
        Input(f"{p}-region", "data"),
        State(f"{p}-regiones", "data"),
    )

    @callback(Output(f"{p}-tarjetas", "children"), Input(f"{p}-region", "data"), Input("data-key", "data"),
              Input("escala", "data"))
    def tarjetas(region, _, escala=None):
        return banco(region, escala)

    @callback(
        Output(f"{p}-ficha", "children"),
        Output(f"{p}-ficha", "hidden"),
        Input(f"{p}-estacion", "data"),
        referencia,
        Input("escala", "data"),
        prevent_initial_call=True,
    )
    def ficha(pedido, ref, escala=None):
        if not pedido or ctx.triggered_id not in (f"{p}-estacion", "escala"):
            return no_update, no_update
        cambio = ctx.triggered_id == "escala"  # la ficha pudo cerrarse: no reabrirla
        return ficha_estacion(pedido["nombre"], ref, escala), no_update if cambio else False

    return {"elegir_capa": elegir_capa, "dibujar": dibujar, "tarjetas": tarjetas, "ficha": ficha}

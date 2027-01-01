from __future__ import annotations

import logging

import dash
from dash import ClientsideFunction, Input, Output, State, callback, clientside_callback, ctx, dcc, html, no_update

from src.dominio import comuna
from src.ui import estado as ui
from src.ui.boletin import comp_error
from src.ui.components import ETIQUETAS_DROPDOWN, opciones_comuna
from src.ui.escalas import leer
from src.ui.iconos import boton, icono
from src.ui.mascota import comp_mascota_reactiva
from src.ui.visor import agarre, registrar, visor

log = logging.getLogger(__name__)

dash.register_page(__name__, path="/", name="Inicio", title="Gale · Aire y clima en tu comuna", order=0,
                   redirect_from=["/hoy"])

MAX_KM_UBICACION = 60


def layout(**_) -> html.Div:
    return html.Div(className="app-mapa inicio", **{"data-pagina": "inicio"}, children=[
        dcc.Store(id="inicio-geo"),
        dcc.Store(id="inicio-geo-comuna", storage_type="session"),
        dcc.Store(id="inicio-aviso"),
        dcc.Store(id="inicio-aviso-eco"),
        html.Div(className="lateral", children=[
            html.Div(className="lado-cab", children=[
                dcc.Dropdown(labels=ETIQUETAS_DROPDOWN, maxHeight=460, optionHeight=48, id="inicio-comuna",
                             options=opciones_comuna(comuna.opciones()), clearable=False, searchable=True,
                             placeholder="Busca tu comuna", className="buscador"),
                boton("ubicacion", "Ir a mi ubicación (L)", "ubicar", id="inicio-ubicar", n_clicks=0),
            ]),
            html.Aside(className="lado", children=[
                agarre(),
                html.Div(id="inicio-hero", className="bl-vigencia", **{"data-asomo": ""}),
                html.Div(id="inicio-avisos", className="bl-vigencia"),
                html.P(id="inicio-fuente", className="lado-fuente"),
                html.Div(id="inicio-mosaico"),
                html.Section([html.H3("Próximos días", className="grupo-titulo"), html.Div(id="inicio-dias")]),
                html.Div(id="inicio-consejos"),
                html.Button([icono("grafico"), html.Span("Datos técnicos"), html.Kbd("T")], id="inicio-abrir-tecnico",
                            className="fila-boton", n_clicks=0, type="button", **{"data-atajo": "t"}),
            ]),
        ]),
        html.Section(className="mapa-area", children=[
            visor("inicio", "Clic: elegir comuna · clic en una estación: su ficha · clic derecho: más opciones"),
            html.Div(id="inicio-tecnico", className="hoja", hidden=True, children=[
                html.Div([html.H2(id="inicio-tecnico-titulo", className="hoja-titulo"),
                          boton("cerrar", "Cerrar (Esc)", id="inicio-cerrar-tecnico", n_clicks=0)], className="hoja-cab"),
                html.Div(id="inicio-tecnico-cuerpo"),
            ]),
        ]),
    ])


dibujar = registrar("inicio", Input("comuna", "data"), State("comuna", "data"))["dibujar"]


clientside_callback(
    f"function(_, guardada) {{ return guardada || {comuna.POR_DEFECTO!r}; }}",
    Output("inicio-comuna", "value"),
    Input("inicio-comuna", "id"),
    State("comuna", "data"),
)

clientside_callback(
    """
    function(nombre, tabla, actual) {
        var r = tabla[nombre] || tabla[""];
        return r === actual ? window.dash_clientside.no_update : r;
    }
    """,
    Output("inicio-region", "data"),
    Input("comuna", "data"),
    State("regiones-comuna", "data"),
    State("inicio-region", "data"),
)

clientside_callback(
    ClientsideFunction("gale", "ordenarComunas"),
    Output("inicio-comuna", "options"),
    Input("inicio-region", "data"),
    State("inicio-comuna", "options"),
    State("regiones-comuna", "data"),
)

clientside_callback(
    ClientsideFunction("gale", "ubicar"),
    Output("inicio-geo", "data"),
    Input("inicio-ubicar", "n_clicks"),
    Input("inicio-ubicar", "id"),
)

clientside_callback(
    ClientsideFunction("gale", "marcarUbicacion"),
    Output("inicio-ubicar", "className"),
    Input("inicio-comuna", "value"),
    Input("inicio-geo-comuna", "data"),
)

clientside_callback(
    ClientsideFunction("gale", "avisar"),
    Output("inicio-aviso-eco", "data"),
    Input("inicio-aviso", "data"),
    prevent_initial_call=True,
)


@callback(
    Output("inicio-comuna", "value", allow_duplicate=True),
    Output("inicio-geo-comuna", "data"),
    Output("inicio-aviso", "data"),
    Input("inicio-geo", "data"),
    prevent_initial_call=True,
)
def ubicar(geo):
    if not geo:
        return no_update, no_update, no_update
    if "error" in geo:
        motivo = ("No diste permiso para usar tu ubicación." if geo["error"] == 1 else "No pudimos obtener tu ubicación.")
        return no_update, None, motivo
    cercana = comuna.mas_cercana(geo["lat"], geo["lon"])
    if cercana is None or cercana[1] > MAX_KM_UBICACION:
        return no_update, None, "Tu ubicación parece estar fuera de Chile."
    return cercana[0], cercana[0], f"Estás en {cercana[0]}."


@callback(
    Output("inicio-comuna", "value", allow_duplicate=True),
    Input("inicio-punto", "data"),
    prevent_initial_call=True,
)
def elegir_en_mapa(punto):
    if not punto:
        return no_update
    return comuna.en_punto(punto["lat"], punto["lon"]) or no_update


@callback(
    Output("comuna", "data", allow_duplicate=True),
    Input("inicio-comuna", "value"),
    State("comuna", "data"),
    prevent_initial_call=True,
)
def guardar_comuna(elegida, guardada):
    return elegida if elegida and elegida != guardada else no_update


@callback(
    Output("inicio-fuente", "children"),
    Output("inicio-avisos", "children"),
    Output("inicio-hero", "children"),
    Output("inicio-mosaico", "children"),
    Output("inicio-dias", "children"),
    Output("inicio-consejos", "children"),
    Input("comuna", "data"),
    Input("data-key", "data"),
    Input("escala", "data"),
)
def actualizar(nombre, _, escala=None):
    vacio = ("", "", "", "", "")
    try:
        e = comuna.estado(nombre)
    except Exception:
        log.exception("Inicio falló (comuna=%s)", nombre)
        return "", "", comp_error("No pudimos calcular el aire y el clima de esta comuna."), *vacio[2:]
    if e is None:
        return "", "", comp_error("No encontramos esa comuna."), *vacio[2:]
    cond = ui.condicion(e)
    cond = leer(cond, e.escalas, escala).consejo if cond else "Regular"
    lluvia = (not e.dias.empty) and e.dias.iloc[0]["prob_lluvia"] >= 60
    mascota = comp_mascota_reactiva(cond, llueve=lluvia, humedad=(e.ahora or {}).get("RH", 50),
                                    viento_ms=(e.ahora or {}).get("ws", 0) / 3.6)
    return (ui.fuente(e), ui.avisos(e, escala), [ui.alerta(e), ui.hero(e, mascota, escala)], ui.mosaico(e, escala),
            ui.proximos(e, escala), ui.que_hacer(e, escala))


@callback(
    Output("inicio-tecnico", "hidden"),
    Output("inicio-tecnico-titulo", "children"),
    Output("inicio-tecnico-cuerpo", "children"),
    Input("inicio-abrir-tecnico", "n_clicks"),
    Input("inicio-cerrar-tecnico", "n_clicks"),
    Input("comuna", "data"),
    Input("theme", "data"),
    State("inicio-tecnico", "hidden"),
    prevent_initial_call=True,
)
def hoja_tecnica(_abrir, _cerrar, nombre, theme, oculta):
    disparo = ctx.triggered_id
    if disparo == "inicio-cerrar-tecnico" or (disparo == "inicio-abrir-tecnico" and not oculta):
        return True, no_update, no_update
    if disparo != "inicio-abrir-tecnico" and oculta:
        return no_update, no_update, no_update
    e = comuna.estado(nombre)
    if e is None:
        return False, "Datos técnicos", comp_error("No encontramos esa comuna.")
    return False, f"Datos técnicos · {e.comuna}", ui.tecnico(e, theme)

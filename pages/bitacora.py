from __future__ import annotations

import time
from datetime import timedelta

import dash
import flask
from dash import ALL, ClientsideFunction, Input, Output, State, callback, clientside_callback, ctx, dcc, html, no_update
from dash.exceptions import PreventUpdate

from src.datos.geo import compacto, normalizar
from src.datos.series import region_por_defecto
from src.dominio import aire_salidas, bitacora, comuna, lugares, rutas
from src.dominio.aire_lugar import aire_en
from src.dominio.exposicion import estimar_exposicion
from src.dominio.hora import hoy_local
from src.ui import bitacora as ui
from src.ui.components import GRAPH_CONFIG
from src.ui.iconos import boton, icono
from src.ui.mapas import mapa_lugares, mapa_rutas
from src.ui.visor import agarre, boton_lado

dash.register_page(__name__, path="/bitacora", name="Mi bitácora", title="Gale · Mi bitácora", order=2)

FILTRO = {"act": "todas", "dia": None, "lugar": None, "texto": ""}


def _usuario(session) -> str | None:
    """bit-session es editable por el usuario; manda la cookie firmada."""
    u = flask.session.get("usuario")
    if not u or not isinstance(session, dict) or session.get("usuario") != u:
        return None
    return u


def _error(texto: str) -> html.P:
    return html.P(texto, className="bl-note is-error")


def _abrir_sesion(ses: dict) -> dict:
    flask.session["usuario"] = ses["usuario"]
    flask.session.permanent = True
    return ses


def _aire_para(sel: dict, region_barra: str | None) -> dict | None:
    lat, lon = sel.get("lat"), sel.get("lon")
    coords = (lat, lon) if lat is not None and lon is not None else lugares.coordenadas(sel.get("nombre"))
    return aire_en(coords, region_barra or region_por_defecto())


def _pulsado() -> bool:
    return bool(ctx.triggered and ctx.triggered[0]["value"])


layout = html.Div(id="bit-root", **{"data-pagina": "bitacora"}, children=[
    dcc.Store(id="bit-session", storage_type="local"),
    dcc.Store(id="bit-refresh", data=0),
    dcc.Store(id="bit-mes"),
    dcc.Store(id="bit-filtro", data=FILTRO),
    dcc.Store(id="bit-lugar-sel"),
    dcc.Store(id="bit-elegir"),
    dcc.Store(id="bit-quitar"),
    dcc.Store(id="bit-abrir"),
    dcc.Store(id="bit-punto"),
    dcc.Store(id="bit-accion"),
    dcc.Store(id="bit-borrada"),
    dcc.Store(id="bit-aviso"),
    dcc.Store(id="bit-eco"),
    dcc.Store(id="bit-vista", data="salidas", storage_type="session"),
    dcc.Store(id="bit-dur", data="todas"),
    dcc.Store(id="bit-ruta-sel"),
    dcc.Store(id="bit-foto"),
    dcc.Store(id="bit-foto-rev", data=0),
    ui.acceso(),
    html.Div(id="bit-app", className="app-mapa bitacora", hidden=True, children=[
        html.Div(className="lateral", children=[
            html.Div(className="lado-cab bit-cab", children=[
                html.Details([
                    html.Summary([html.Span(id="bit-inicial", className="avatar"),
                                  html.Span(id="bit-nombre", className="bit-nombre"), icono("chevron", "chev")],
                                 title="Tu cuenta"),
                    html.Div([
                        html.Div(id="bit-arroba", className="menu-ctx-titulo"),
                        html.Button([icono("camara"), "Cambiar foto"], className="menu-item", type="button",
                                    **{"data-bit": "foto"}),
                        html.Button([icono("basura"), "Quitar foto"], id="bit-foto-quitar", className="menu-item",
                                    type="button", hidden=True, **{"data-bit": "sin-foto"}),
                        html.Button([icono("salir"), "Cerrar sesión"], id="bit-logout-btn", n_clicks=0,
                                    className="menu-item", type="button"),
                    ], className="menu-lista", role="menu"),
                ], className="menu menu-usuario"),
                html.Button([icono("mas"), html.Span("Nueva salida"), html.Kbd("N")], id="bit-nueva", n_clicks=0,
                            className="btn-nueva", type="button"),
            ]),
            html.Aside(id="bit-lado", className="lado vista-salidas", children=[
                agarre(),
                ui.vistas(),
                html.Div(className="mes-nav", **{"data-asomo": ""}, children=[
                    html.Button(id="bit-mes-titulo", className="mes-titulo", n_clicks=0, type="button",
                                title="Volver al mes actual"),
                    boton("chevron", "Mes anterior (←)", "mes-ant", id="bit-mes-prev", n_clicks=0),
                    boton("chevron", "Mes siguiente (→)", "mes-sig", id="bit-mes-next", n_clicks=0),
                ]),
                html.Div(id="bit-v-salidas", className="bit-vista", children=[
                    html.Div(id="bit-resumen"),
                    html.Details([
                        html.Summary([icono("calendario"), html.Span("Calendario"),
                                      html.Span(id="bit-cal-resumen", className="sec-n")], className="sec-cab"),
                        html.Div(id="bit-calendario", className="sec-cuerpo"),
                    ], className="sec bit-cal"),
                    html.Section(className="historial", children=[
                        html.Div([html.H3(id="bit-lista-titulo", className="grupo-titulo"),
                                  html.Span(id="bit-lista-n", className="sec-n")], className="historial-cab"),
                        html.Div(className="bit-filtros", children=[
                            html.Div([html.Button(t, id={"type": "bit-act", "act": k}, n_clicks=0, type="button",
                                                  className="seg on" if k == "todas" else "seg")
                                      for k, t in ui.FILTROS_ACTIVIDAD], className="seg-group"),
                            html.Label([icono("buscar"),
                                        dcc.Input(id="bit-buscar", type="search", placeholder="Buscar lugar o nota  /",
                                                  debounce=0.25, className="buscar-input")],
                                       className="buscar-caja", title="Busca en todas tus salidas (/)"),
                        ]),
                        html.Div(id="bit-activos", className="filtros-activos"),
                        html.Div(id="bit-lista"),
                    ]),
                ]),
                html.Div(id="bit-v-rutas", className="bit-vista", hidden=True, children=[
                    html.Div([html.H3("Rutas para hoy", className="grupo-titulo"),
                              html.Span(id="bit-rutas-n", className="sec-n")], className="historial-cab",
                             **{"data-asomo": ""}),
                    html.P("Primero las de aire más limpio ahora: el MP2,5 medido más cerca del inicio, menos lo que "
                           "limpia la altura.", className="bl-note"),
                    html.Div([html.Button(t, id={"type": "bit-dur", "k": k}, n_clicks=0, type="button",
                                          className="seg on" if k == "todas" else "seg")
                              for k, t in ui.DURACIONES], className="seg-group bit-durs"),
                    html.Div(id="bit-rutas"),
                    html.P(id="bit-rutas-fuente", className="bl-note"),
                ]),
                html.Div(id="bit-v-aire", className="bit-vista", hidden=True, children=html.Div(id="bit-aire")),
            ]),
        ]),
        html.Section(className="mapa-area", children=[
            html.Div(id="bit-visor", className="bvisor", children=[
                dcc.Graph(id="bit-mapa", config=GRAPH_CONFIG, className="visor-graph",
                          style={"position": "absolute", "inset": 0, "height": "100%", "width": "100%"}),
                html.Div([
                    boton_lado(),
                    boton("maximizar", "Pantalla completa (F)", "visor-full", **{"data-bit": "full"}),
                    boton("centrar", "Ver todos mis lugares (C)", **{"data-bit": "encuadrar"}),
                    boton("teclado", "Atajos de teclado (?)", **{"data-accion": "atajos"}),
                ], className="visor-ctrl"),
                html.Div(id="bit-ley", className="visor-ley"),
                html.Div(id="bit-mapa-vacio", className="mapa-vacio", hidden=True, children=[
                    icono("pin"),
                    html.P("Aquí aparecerán los lugares donde sales.", className="mapa-vacio-t"),
                    html.P("Clic derecho en el mapa para registrar una salida en ese punto.", className="bl-note"),
                ]),
                html.P("Clic en un lugar: sus salidas · clic derecho: registrar una salida ahí", className="visor-ayuda"),
                html.Aside(id="bit-ficha", className="visor-ficha", hidden=True, **{"aria-live": "polite"}),
                ui.formulario(),
            ]),
        ]),
    ]),
    html.Div(id="bit-deshacer", className="deshacer", hidden=True, role="status", children=[
        html.Span(id="bit-deshacer-txt"),
        html.Button([icono("deshacer"), "Deshacer"], id="bit-deshacer-btn", n_clicks=0, type="button"),
    ]),
])


@callback(
    Output("bit-acceso", "hidden"),
    Output("bit-app", "hidden"),
    Output("bit-nombre", "children"),
    Output("bit-inicial", "children"),
    Output("bit-inicial", "className"),
    Output("bit-inicial", "style"),
    Output("bit-foto-quitar", "hidden"),
    Output("bit-arroba", "children"),
    Input("bit-session", "data"),
    Input("bit-foto-rev", "data"),
)
def _sesion(session, _):
    u = _usuario(session)
    if not u:
        return False, True, "", "", "avatar", {}, True, ""
    nombre = session.get("nombre") or u
    foto = bitacora.foto_de(u)
    if foto:
        return True, False, nombre, "", "avatar con-foto", {"backgroundImage": f"url({foto})"}, False, f"@{u}"
    return True, False, nombre, nombre[:1].upper(), "avatar", {}, True, f"@{u}"


@callback(
    Output("bit-foto-rev", "data"),
    Output("bit-aviso", "data", allow_duplicate=True),
    Input("bit-foto", "data"),
    State("bit-session", "data"),
    State("bit-foto-rev", "data"),
    prevent_initial_call=True,
)
def _foto(pedido, session, rev):
    u = _usuario(session)
    if not u or not isinstance(pedido, dict):
        raise PreventUpdate
    ok, msg = bitacora.guardar_foto(u, pedido.get("foto"))
    return (rev or 0) + 1 if ok else no_update, msg


clientside_callback(
    """
    function() {
        var t = window.dash_clientside.callback_context.triggered;
        var crear = !!t.length && t[0].prop_id.indexOf("bit-tab-crear") === 0;
        return [crear, !crear, crear ? "seg" : "seg on", crear ? "seg on" : "seg"];
    }
    """,
    Output("bit-entrar", "hidden"),
    Output("bit-crear", "hidden"),
    Output("bit-tab-entrar", "className"),
    Output("bit-tab-crear", "className"),
    Input("bit-tab-entrar", "n_clicks"),
    Input("bit-tab-crear", "n_clicks"),
    prevent_initial_call=True,
)


@callback(
    Output("bit-session", "data", allow_duplicate=True),
    Output("bit-login-msg", "children"),
    Input("bit-login-btn", "n_clicks"),
    Input("bit-login-user", "n_submit"),
    Input("bit-login-pass", "n_submit"),
    State("bit-login-user", "value"),
    State("bit-login-pass", "value"),
    prevent_initial_call=True,
)
def _login(_n, _s1, _s2, user, pwd):
    if not _pulsado():
        raise PreventUpdate
    ok, msg, ses = bitacora.autenticar_usuario(user, pwd)
    if not ok:
        return no_update, _error(msg)
    return _abrir_sesion(ses), ""


@callback(
    Output("bit-session", "data", allow_duplicate=True),
    Output("bit-reg-msg", "children"),
    Input("bit-reg-btn", "n_clicks"),
    Input("bit-reg-name", "n_submit"),
    Input("bit-reg-user", "n_submit"),
    Input("bit-reg-pass", "n_submit"),
    State("bit-reg-user", "value"),
    State("bit-reg-name", "value"),
    State("bit-reg-pass", "value"),
    prevent_initial_call=True,
)
def _registrar(_n, _s1, _s2, _s3, user, name, pwd):
    if not _pulsado():
        raise PreventUpdate
    ok, msg = bitacora.registrar_usuario(user, name, pwd)
    if not ok:
        return no_update, _error(msg)
    _, _, ses = bitacora.autenticar_usuario(user, pwd)
    return _abrir_sesion(ses), ""


@callback(
    Output("bit-session", "data", allow_duplicate=True),
    Input("bit-logout-btn", "n_clicks"),
    prevent_initial_call=True,
)
def _salir(n):
    if not n:
        raise PreventUpdate
    flask.session.pop("usuario", None)
    return None


@callback(
    Output("bit-mes", "data"),
    Input("bit-mes-prev", "n_clicks"),
    Input("bit-mes-next", "n_clicks"),
    Input("bit-mes-titulo", "n_clicks"),
    State("bit-mes", "data"),
)
def _mes(_p, _n, _t, actual):
    hoy = hoy_local()
    if not isinstance(actual, dict) or ctx.triggered_id == "bit-mes-titulo":
        return {"año": hoy.year, "mes": hoy.month}
    año, mes = actual["año"], actual["mes"]
    if ctx.triggered_id == "bit-mes-prev":
        año, mes = (año - 1, 12) if mes == 1 else (año, mes - 1)
    elif ctx.triggered_id == "bit-mes-next" and (año, mes) < (hoy.year, hoy.month):
        año, mes = (año + 1, 1) if mes == 12 else (año, mes + 1)
    else:
        raise PreventUpdate
    return {"año": año, "mes": mes}


@callback(
    Output("bit-filtro", "data"),
    Input({"type": "bit-act", "act": ALL}, "n_clicks"),
    Input({"type": "bit-dia", "fecha": ALL}, "n_clicks"),
    Input("bit-elegir", "data"),
    Input("bit-quitar", "data"),
    Input("bit-buscar", "value"),
    Input("bit-mes", "data"),
    State("bit-filtro", "data"),
    prevent_initial_call=True,
)
def _filtrar(_a, _d, elegir, quitar, texto, _mes, f):
    f = {**FILTRO, **(f or {})}
    t = ctx.triggered_id
    if isinstance(t, dict):
        if not _pulsado():
            raise PreventUpdate
        if t["type"] == "bit-act":
            f["act"] = t["act"]
        else:
            f["dia"] = None if f["dia"] == t["fecha"] else t["fecha"]
    elif t == "bit-elegir" and elegir:
        f["lugar"] = elegir["lugar"]
    elif t == "bit-quitar" and quitar and quitar.get("k") in ("dia", "lugar"):
        f[quitar["k"]] = None
    elif t == "bit-buscar":
        f["texto"] = (texto or "").strip()
    elif t == "bit-mes" and f["dia"]:
        f["dia"] = None
    else:
        raise PreventUpdate
    return f


clientside_callback(
    "function(f, actual) { var l = (f && f.lugar) || null; return l === actual ? window.dash_clientside.no_update : l; }",
    Output("bit-lugar-sel", "data"),
    Input("bit-filtro", "data"),
    State("bit-lugar-sel", "data"),
)


def _filtradas(regs: list[dict], del_mes: list[dict], f: dict) -> list[dict]:
    base = regs if f["texto"] or f["lugar"] else del_mes
    if f["act"] != "todas":
        base = [r for r in base if r.get("actividad") == f["act"]]
    if f["dia"]:
        base = [r for r in base if r["fecha"] == f["dia"]]
    if f["lugar"]:
        base = [r for r in base if bitacora.clave_lugar(r.get("comuna_lugar")) == f["lugar"]]
    if f["texto"]:
        q = compacto(f["texto"])
        base = [r for r in base if q in compacto(f"{r.get('comuna_lugar', '')} {r.get('notas', '')}")]
    return base


@callback(
    Output("bit-mes-titulo", "children"),
    Output("bit-resumen", "children"),
    Output("bit-calendario", "children"),
    Output("bit-cal-resumen", "children"),
    Output("bit-lista-titulo", "children"),
    Output("bit-lista-n", "children"),
    Output("bit-lista", "children"),
    Output("bit-activos", "children"),
    Output({"type": "bit-act", "act": ALL}, "className"),
    Input("bit-session", "data"),
    Input("bit-refresh", "data"),
    Input("bit-mes", "data"),
    Input("bit-filtro", "data"),
)
def _panel(session, _, cal, f):
    u = _usuario(session)
    if not u or not isinstance(cal, dict):
        raise PreventUpdate
    f = {**FILTRO, **(f or {})}
    año, mes = cal["año"], cal["mes"]
    regs = bitacora.listar_registros(u)
    del_mes = bitacora.del_mes(regs, año, mes)
    clases = ["seg on" if o["id"]["act"] == f["act"] else "seg" for o in ctx.outputs_list[-1]]
    titulo = ui.MESES[mes - 1].capitalize() + ("" if año == hoy_local().year else f" {año}")
    resumen, cal_ui = ui.resumen_mes(regs, del_mes, mes), ui.calendario(regs, año, mes, f["dia"])
    cal_txt = ui.cal_resumen(regs, año, mes)
    if not regs:
        return titulo, resumen, cal_ui, cal_txt, "Tus salidas", "", ui.bienvenida(), [], clases
    amplio = bool(f["texto"] or f["lugar"])
    filas = _filtradas(regs, del_mes, f)
    filtrado = amplio or f["dia"] or f["act"] != "todas"
    vacio = ("Ninguna salida coincide con estos filtros." if filtrado else
             f"No registraste salidas en {ui.MESES[mes - 1]}. Toca un día del calendario para agregar una.")
    nombres = {bitacora.clave_lugar(r.get("comuna_lugar")): r.get("comuna_lugar") for r in regs}
    return (titulo, resumen, cal_ui, cal_txt, "Resultados" if amplio else f"Salidas de {ui.MESES[mes - 1]}",
            str(len(filas)), ui.lista(filas, amplio, vacio), ui.activos(f, nombres), clases)


def _puntos(u: str) -> tuple[list[dict], list[str], list[dict]]:
    regs = bitacora.listar_registros(u)
    puntos, sin_ubicar = bitacora.lugares_registrados(regs)
    return puntos, sin_ubicar, regs


def _sugeridas(region: str | None) -> list[dict]:
    return rutas.sugeridas(region or region_por_defecto())


def _detalle_ruta(s: dict) -> str:
    return f"{ui.duracion(s['minutos'])} · {ui.aire_ruta(s)}"


@callback(
    Output("bit-mapa", "figure"),
    Output("bit-ley", "children"),
    Output("bit-mapa-vacio", "hidden"),
    Input("bit-session", "data"),
    Input("bit-refresh", "data"),
    Input("theme", "data"),
    Input("bit-lugar-sel", "data"),
    Input("bit-vista", "data"),
    Input("bit-ruta-sel", "data"),
    State("comuna", "data"),
    State("region", "data"),
)
def _mapa(session, _, tema, sel, vista, ruta_sel, nombre_comuna, region):
    u = _usuario(session)
    if not u:
        raise PreventUpdate
    if vista == "rutas":
        sug = [{**s, "detalle": _detalle_ruta(s)} for s in _sugeridas(region)]
        return mapa_rutas(sug, tema, ruta_sel), ui.leyenda_rutas(len(sug), rutas.fuente()), True
    puntos, sin_ubicar, _ = _puntos(u)
    c = comuna.buscar(nombre_comuna)
    para_mapa = [{**p, "ultima": ui.fecha_corta(p["ultima"]),
                  "cod": lugares.codificar({"nombre": p["lugar"], "lat": p["lat"], "lon": p["lon"]})} for p in puntos]
    fig = mapa_lugares(para_mapa, tema, sel, (c.lat, c.lon) if c else None)
    return fig, ui.leyenda(puntos, sin_ubicar), bool(puntos)


@callback(
    Output("bit-ficha", "children"),
    Output("bit-ficha", "hidden"),
    Input("bit-lugar-sel", "data"),
    Input("bit-refresh", "data"),
    Input("bit-vista", "data"),
    Input("bit-ruta-sel", "data"),
    State("bit-session", "data"),
    State("region", "data"),
)
def _ficha(sel, _, vista, ruta_sel, session, region):
    u = _usuario(session)
    if vista == "rutas":
        r = rutas.por_id(ruta_sel)
        if not u or r is None:
            return [], True
        return ui.ficha_ruta(rutas.evaluar(r, region or region_por_defecto())), False
    if not sel or not u:
        return [], True
    puntos, _, regs = _puntos(u)
    p = next((p for p in puntos if p["clave"] == sel), None)
    if p is None:
        return [], True
    return ui.ficha_lugar(p, regs), False


clientside_callback(
    """
    function(_n, actual) {
        var t = window.dash_clientside.callback_context.triggered;
        if (!t.length || !t[0].value) return window.dash_clientside.no_update;
        var v = JSON.parse(t[0].prop_id.slice(0, t[0].prop_id.lastIndexOf("."))).v;
        return v === actual ? window.dash_clientside.no_update : v;
    }
    """,
    Output("bit-vista", "data"),
    Input({"type": "bit-vista-btn", "v": ALL}, "n_clicks"),
    State("bit-vista", "data"),
    prevent_initial_call=True,
)

clientside_callback(
    """
    function(v) {
        var orden = ["salidas", "rutas", "aire"];
        v = orden.indexOf(v) >= 0 ? v : "salidas";
        return [v !== "salidas", v !== "rutas", v !== "aire", "lado vista-" + v,
                orden.map(function (k) { return k === v ? "seg on" : "seg"; })];
    }
    """,
    Output("bit-v-salidas", "hidden"),
    Output("bit-v-rutas", "hidden"),
    Output("bit-v-aire", "hidden"),
    Output("bit-lado", "className"),
    Output({"type": "bit-vista-btn", "v": ALL}, "className"),
    Input("bit-vista", "data"),
)


@callback(
    Output("bit-rutas", "children"),
    Output("bit-rutas-n", "children"),
    Output("bit-rutas-fuente", "children"),
    Output("bit-dur", "data"),
    Output({"type": "bit-dur", "k": ALL}, "className"),
    Input("bit-vista", "data"),
    Input("bit-ruta-sel", "data"),
    Input({"type": "bit-dur", "k": ALL}, "n_clicks"),
    State("bit-dur", "data"),
    State("region", "data"),
)
def _rutas(vista, sel, _d, dur, region):
    if vista != "rutas":
        raise PreventUpdate
    if isinstance(ctx.triggered_id, dict):
        if not _pulsado():
            raise PreventUpdate
        dur = ctx.triggered_id["k"]
    dur = dur or "todas"
    sug = _sugeridas(region)
    lista = ui.rutas_lista(sug, sel, dur)
    n = sum(ui.en_duracion(s["minutos"], dur) for s in sug)
    clases = ["seg on" if o["id"]["k"] == dur else "seg" for o in ctx.outputs_list[-1]]
    fuente = (f"Senderos: {rutas.fuente()}. Duración con la regla de Naismith (5 km/h y una hora más por cada "
              "600 m de subida). Solo rutas de la Región Metropolitana por ahora.")
    return lista, str(n), fuente, dur, clases


@callback(
    Output("bit-aire", "children"),
    Input("bit-session", "data"),
    Input("bit-refresh", "data"),
    Input("bit-mes", "data"),
    Input("bit-vista", "data"),
)
def _tu_aire(session, _, cal, vista):
    u = _usuario(session)
    if vista != "aire" or not u or not isinstance(cal, dict):
        raise PreventUpdate
    año, mes = cal["año"], cal["mes"]
    return ui.tu_aire(aire_salidas.resumen(bitacora.listar_registros(u), año, mes), año, mes)


@callback(
    Output("bit-form", "hidden"),
    Output("bit-fecha", "date"),
    Output("bit-actividad", "value"),
    Output("bit-lugar", "value"),
    Output("bit-lugar", "options", allow_duplicate=True),
    Output("bit-duracion", "value"),
    Output("bit-distancia", "value"),
    Output("bit-altitud", "value"),
    Output("bit-notas", "value"),
    Output("bit-save-msg", "children", allow_duplicate=True),
    Input("bit-nueva", "n_clicks"),
    Input("bit-abrir", "data"),
    State("bit-lugar", "options"),
    State("bit-form", "hidden"),
    prevent_initial_call=True,
)
def _abrir(n, pedido, opciones, cerrado):
    nueva = ctx.triggered_id == "bit-nueva"
    if (nueva and not n) or (not nueva and not pedido):
        raise PreventUpdate
    pedidos = {} if nueva else pedido.get("campos") or {}
    # al abrirlo parte limpio; si ya está abierto solo cambia lo pedido (p. ej. el lugar al hacer clic en el mapa)
    campos = {"fecha": hoy_local().isoformat(), "lugar": None, "notas": "", **pedidos} if cerrado or nueva else pedidos
    lugar = campos.get("lugar", no_update)
    ops = no_update
    if isinstance(lugar, str):
        ops = [{"label": lugares.decodificar(lugar)["nombre"], "value": lugar},
               *(o for o in opciones or [] if o.get("value") != lugar)]
    return (False, campos.get("fecha", no_update), campos.get("actividad", no_update), lugar, ops,
            campos.get("duracion", no_update), campos.get("distancia", no_update), campos.get("altitud", no_update),
            campos.get("notas", no_update), "")


clientside_callback(
    "function(n) { return n ? true : window.dash_clientside.no_update; }",
    Output("bit-form", "hidden", allow_duplicate=True),
    Input("bit-form-cerrar", "n_clicks"),
    prevent_initial_call=True,
)


@callback(
    Output("bit-fecha", "date", allow_duplicate=True),
    Input("bit-hoy", "n_clicks"),
    Input("bit-ayer", "n_clicks"),
    prevent_initial_call=True,
)
def _fecha_rapida(_h, _a):
    hoy = hoy_local()
    return (hoy - timedelta(days=1) if ctx.triggered_id == "bit-ayer" else hoy).isoformat()


@callback(
    Output("bit-abrir", "data", allow_duplicate=True),
    Input({"type": "bit-dia-libre", "fecha": ALL}, "n_clicks"),
    prevent_initial_call=True,
)
def _dia_libre(_):
    if not isinstance(ctx.triggered_id, dict) or not _pulsado():
        raise PreventUpdate
    return {"campos": {"fecha": ctx.triggered_id["fecha"], "lugar": None, "notas": ""}, "t": time.time()}


@callback(
    Output("bit-abrir", "data", allow_duplicate=True),
    Input("bit-punto", "data"),
    prevent_initial_call=True,
)
def _punto(p):
    if not p:
        raise PreventUpdate
    lat, lon = float(p["lat"]), float(p["lon"])
    cerca = lugares.del_catalogo_cerca(lat, lon)
    if cerca:
        nombre, lat, lon = cerca["nombre"], cerca["lat"], cerca["lon"]
    else:
        nombre = comuna.en_punto(lat, lon) or f"{lat:.4f}, {lon:.4f}"
    return {"campos": {"lugar": lugares.codificar({"nombre": nombre, "lat": lat, "lon": lon})}, "t": time.time()}


def _opcion_lugar(l: dict, consulta: str) -> dict:
    detalle = " · ".join(filter(None, [l.get("tipo"), lugares.detalle_region(l)]))
    # texto y no componentes: Dash 4 deja en blanco la primera etiqueta-componente al cambiar las opciones con la
    # lista abierta. El salto de línea lo separa en dos renglones por CSS.
    # El Dropdown filtra por «search»: con la consulta adentro no oculta lo que encontró el servidor.
    return {"label": f"{l['nombre']}\n{detalle}" if detalle else l["nombre"],
            "value": lugares.codificar(l),
            "search": " ".join(filter(None, [consulta, l["nombre"], normalizar(l["nombre"]), l.get("tipo")]))}


@callback(
    Output("bit-lugar", "options"),
    Output("bit-lugar-hint", "children"),
    Input("bit-lugar", "search_value"),
    Input("region", "data"),
    State("bit-lugar", "value"),
)
def _buscar_lugar(consulta, region_nombre, actual):
    region = lugares.region_de(region_nombre)
    consulta = (consulta or "").strip()
    resultados, estado = lugares.buscar(consulta, region=region)
    opciones = [_opcion_lugar(l, consulta) for l in resultados]
    if len(consulta) >= 2:
        opciones.append({"label": f"Usar «{consulta}» (ubicación aproximada)",
                         "value": lugares.codificar({"nombre": consulta}), "search": consulta})
    if actual and all(o["value"] != actual for o in opciones):
        opciones.insert(0, {"label": lugares.decodificar(actual)["nombre"], "value": actual})
    if estado == "sin_conexion":
        hint = "Sin conexión a OpenStreetMap: solo comunas y lugares del catálogo. También puedes hacer clic en el mapa."
    elif estado == "ok":
        hint = "Resultados del catálogo y de OpenStreetMap (© colaboradores de OSM). También puedes hacer clic en el mapa."
    else:
        hint = "Escribe para buscar, o haz clic en el mapa para elegir el punto."
    return opciones, hint


@callback(
    Output("bit-preview", "children"),
    Input("bit-actividad", "value"),
    Input("bit-lugar", "value"),
    Input("bit-duracion", "value"),
    Input("bit-distancia", "value"),
    Input("bit-altitud", "value"),
    Input("bit-fecha", "date"),
    State("region", "data"),
)
def _estimar(act, lugar, dur, dist, alt, fecha, region_barra):
    sel = lugares.decodificar(lugar)
    if not sel["nombre"]:
        return html.P("Elige el lugar para estimar el MP2,5 que respiraste.", className="estim estim-espera")
    aire = _aire_para(sel, region_barra)
    if aire is None:
        return html.P("No hay mediciones de aire cerca de este lugar: no se puede estimar.", className="estim estim-espera")
    exp = estimar_exposicion(
        actividad=act or "Trekking", pm25_base=aire["pm25"], pm10_base=aire["pm10"], condicion=aire["condicion"],
        duracion_min=float(dur) if dur else None, distancia_km=float(dist) if dist else None,
        altitud_m=float(alt) if alt else None, comuna_lugar=sel["nombre"],
    )
    return ui.estimacion(exp, aire, fecha)


@callback(
    Output("bit-save-msg", "children"),
    Output("bit-refresh", "data"),
    Output("bit-form", "hidden", allow_duplicate=True),
    Output("bit-aviso", "data"),
    Output("bit-mes", "data", allow_duplicate=True),
    Input("bit-save-btn", "n_clicks"),
    State("bit-session", "data"),
    State("bit-fecha", "date"),
    State("bit-lugar", "value"),
    State("bit-actividad", "value"),
    State("bit-duracion", "value"),
    State("bit-distancia", "value"),
    State("bit-altitud", "value"),
    State("bit-notas", "value"),
    State("bit-refresh", "data"),
    State("region", "data"),
    State("bit-mes", "data"),
    prevent_initial_call=True,
)
def _guardar(n, session, fecha, lugar, act, dur, dist, alt, notas, ref, region_barra, mes):
    u = _usuario(session)
    if not n or not u:
        raise PreventUpdate
    sel = lugares.decodificar(lugar)
    if not sel["nombre"]:
        return _error("Elige el lugar de la salida."), no_update, no_update, no_update, no_update
    aire = _aire_para(sel, region_barra)
    if aire is None:
        return (_error("No hay mediciones de aire para este lugar: no se puede estimar el MP2,5."),
                no_update, no_update, no_update, no_update)
    ok, msg = bitacora.agregar_registro(
        usuario=u, fecha=fecha, comuna_lugar=sel["nombre"], actividad=act, notas=notas, duracion_min=dur,
        distancia_km=dist, altitud_m=alt, pm25_ref=aire["pm25"], pm10_ref=aire["pm10"],
        condicion_ref=aire["condicion"], fuente_aire=aire["fuente"], lat=sel["lat"], lon=sel["lon"],
    )
    if not ok:
        return _error(msg), no_update, no_update, no_update, no_update
    regs = bitacora.listar_registros(u)
    nueva = next((r for r in regs if r["id"] == msg), None)
    racha = bitacora.racha_actual(regs)
    aviso = f"Salida guardada: {ui.cifra(nueva['pm25_inhalado_ug'] if nueva else 0)} µg de MP2,5."
    if racha >= 2:
        aviso += f" Llevas {racha} días seguidos."
    destino = {"año": int(fecha[:4]), "mes": int(fecha[5:7])}
    return "", (ref or 0) + 1, True, aviso, destino if destino != mes else no_update


clientside_callback(
    ClientsideFunction("gale", "avisar"),
    Output("bit-eco", "data"),
    Input("bit-aviso", "data"),
    prevent_initial_call=True,
)


@callback(
    Output("bit-refresh", "data", allow_duplicate=True),
    Output("bit-borrada", "data"),
    Output("bit-deshacer", "hidden"),
    Output("bit-deshacer-txt", "children"),
    Output("bit-abrir", "data", allow_duplicate=True),
    Input("bit-accion", "data"),
    State("bit-session", "data"),
    State("bit-refresh", "data"),
    prevent_initial_call=True,
)
def _accion(acc, session, ref):
    u = _usuario(session)
    if not u or not isinstance(acc, dict):
        raise PreventUpdate
    if acc.get("accion") == "borrar":
        r = bitacora.eliminar_registro(u, acc.get("id"))
        if r is None:
            raise PreventUpdate
        return (ref or 0) + 1, r, False, f"Eliminaste {r['comuna_lugar']} del {ui.fecha_corta(r['fecha'])}", no_update
    if acc.get("accion") == "repetir":
        r = bitacora.registro(u, acc.get("id"))
        if r is None:
            raise PreventUpdate
        campos = {"fecha": hoy_local().isoformat(), "actividad": r["actividad"],
                  "lugar": lugares.codificar({"nombre": r["comuna_lugar"], "lat": r.get("lat"), "lon": r.get("lon")}),
                  "duracion": r.get("duracion_min"), "distancia": r.get("distancia_km"), "altitud": r.get("altitud_m"),
                  "notas": ""}
        return no_update, no_update, no_update, no_update, {"campos": campos, "t": time.time()}
    raise PreventUpdate


@callback(
    Output("bit-refresh", "data", allow_duplicate=True),
    Output("bit-deshacer", "hidden", allow_duplicate=True),
    Output("bit-aviso", "data", allow_duplicate=True),
    Input("bit-deshacer-btn", "n_clicks"),
    State("bit-borrada", "data"),
    State("bit-session", "data"),
    State("bit-refresh", "data"),
    prevent_initial_call=True,
)
def _deshacer(n, borrada, session, ref):
    u = _usuario(session)
    if not n or not u or not borrada:
        raise PreventUpdate
    if not bitacora.restaurar_registro(u, borrada):
        return no_update, True, "No se pudo restaurar la salida."
    return (ref or 0) + 1, True, "Salida restaurada."


clientside_callback(
    """
    function(borrada) {
        if (!borrada) return window.dash_clientside.no_update;
        var marca = Date.now();
        window._galeDeshacer = marca;
        setTimeout(function () {
            if (window._galeDeshacer === marca) window.dash_clientside.set_props("bit-deshacer", {hidden: true});
        }, 8000);
        return window.dash_clientside.no_update;
    }
    """,
    Output("bit-eco", "data", allow_duplicate=True),
    Input("bit-borrada", "data"),
    prevent_initial_call=True,
)

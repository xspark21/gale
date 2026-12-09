"""Página de cuenta y bitácora personal para trekking, caminatas y trotes."""
from __future__ import annotations

import calendar

import dash
import plotly.express as px
from dash import (
    ALL,
    Input,
    Output,
    State,
    callback,
    clientside_callback,
    ctx,
    dcc,
    html,
)
from dash.exceptions import PreventUpdate

from src.boletin.mapa_estaciones import resolver_estaciones
from src.boletin.prototipo import (
    cargar_catalogo,
    clasificar,
    estado_de_escenario,
    hoy_local,
    obtener_estado,
    parse_estado,
)
from src.dominio import aire_regional, bitacora, lugares
from src.dominio.exposicion import PERFILES_ACTIVIDAD, estimar_exposicion
from src.ui.mascota import NOMBRE_MASCOTA, comp_mascota_reactiva

dash.register_page(__name__, path="/bitacora", name="Mi Bitácora", order=4)


def _opciones_escenario():
    catalogo = cargar_catalogo()
    return [{"label": "Estado activo hoy", "value": "__activo__"}] + [
        {"label": v.get("nombre", k), "value": k}
        for k, v in catalogo.items()
        if isinstance(v, dict)
    ]


def _resolver_aire_contexto(escenario_clave: str | None, comuna_lugar: str | None):
    try:
        if escenario_clave and escenario_clave != "__activo__":
            raw = estado_de_escenario(escenario_clave)
            est = parse_estado(raw, hoy_local())
        else:
            est = obtener_estado(hoy_local())
        _, _, pron = est.dias[0]
        pm10, pm25 = pron.pm10, pron.pm25
        fuente = est.fuente or "Pronóstico RM"
    except Exception:  # noqa: BLE001
        pm10, pm25, fuente = 135.0, 55.0, "Referencia base"

    estaciones = resolver_estaciones(pm10, pm25)
    lugar = (comuna_lugar or "").strip().lower()
    elegida = None
    if lugar:
        for e in estaciones:
            if e["comuna"].lower() in lugar or lugar in e["comuna"].lower():
                elegida = e
                break
    if elegida is None and estaciones:
        elegida = min(estaciones, key=lambda x: x["icap"])

    if elegida:
        pm25_ref = float(elegida["pm25"])
        pm10_ref = float(elegida["pm10"])
        cond_ref = elegida["condicion"]
        fuente_txt = f"{fuente} · Estación {elegida['comuna']}"
    else:
        pm25_ref, pm10_ref = pm25, pm10
        cond_ref = clasificar(pm10, pm25).condicion
        fuente_txt = fuente

    return pm25_ref, pm10_ref, cond_ref, fuente_txt


MESES = ["", "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
         "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


def _calendario(usuario: str, anio: int, mes: int):
    datos = bitacora.datos_calendario(usuario, anio, mes)
    hoy = hoy_local()
    celdas = [html.Div(d, className="cal-head") for d in ["L", "M", "X", "J", "V", "S", "D"]]
    for semana in calendar.monthcalendar(anio, mes):
        for d in semana:
            if d == 0:
                celdas.append(html.Div(className="cal-dia vacio"))
                continue
            info = datos.get(d)
            clase = "cal-dia"
            if info:
                clase += f" activo n{min(info['n'], 3)}"
            if (anio, mes, d) == (hoy.year, hoy.month, hoy.day):
                clase += " hoy"
            celdas.append(html.Div(
                d,
                className=clase,
                title=f"{info['n']} salida(s) · {info['km']:g} km · {info['pm25']:g} µg MP2,5" if info else "",
            ))
    salidas = sum(i["n"] for i in datos.values())
    km = sum(i["km"] for i in datos.values())
    return html.Div([
        html.Div(className="cal-stats", children=[
            html.Div([html.Strong(f"{bitacora.racha_actual(usuario)}"), html.Span("días de racha")]),
            html.Div([html.Strong(f"{len(datos)}"), html.Span("días activos")]),
            html.Div([html.Strong(f"{salidas}"), html.Span("salidas")]),
            html.Div([html.Strong(f"{km:g}"), html.Span("km")]),
        ]),
        html.Div(celdas, className="cal-grid"),
    ])


def _mapa_lugares(usuario: str, tema: str | None):
    puntos, sin_ubicar = bitacora.lugares_registrados(usuario)
    nota = None
    if sin_ubicar:
        nota = html.P(
            "No pude ubicar en el mapa: " + ", ".join(sin_ubicar[:5])
            + (" …" if len(sin_ubicar) > 5 else "")
            + ". Agrega el nombre de la comuna (ej. «Cerro Pochoco, Lo Barnechea»).",
            className="bl-note",
        )
    if not puntos:
        return html.Div([html.P("Aún no hay lugares con ubicación conocida.", className="bl-note"), nota or ""])

    lats, lons = [p["lat"] for p in puntos], [p["lon"] for p in puntos]
    span = max(max(lats) - min(lats), max(lons) - min(lons))
    zoom = 11 if span < 0.05 else 9 if span < 0.5 else 6 if span < 5 else 4
    estilo = "carto-darkmatter" if tema == "dark" else "carto-positron"
    kwargs = dict(
        lat="lat", lon="lon", size="visitas", size_max=22, hover_name="lugar",
        hover_data={"visitas": True, "ultima": True, "actividades": True, "lat": False, "lon": False},
        zoom=zoom, center={"lat": sum(lats) / len(lats), "lon": sum(lons) / len(lons)},
        color_discrete_sequence=["#2e9e6b"],
    )
    if hasattr(px, "scatter_map"):          # Plotly >= 5.24
        fig = px.scatter_map(puntos, map_style=estilo, **kwargs)
    else:
        fig = px.scatter_mapbox(puntos, mapbox_style=estilo, **kwargs)
    fig.update_layout(margin=dict(l=0, r=0, t=0, b=0), height=380, paper_bgcolor="rgba(0,0,0,0)")
    return html.Div([dcc.Graph(figure=fig, config={"displayModeBar": False}), nota or ""])


def _aire_para(sel: dict, escenario: str | None, region_barra: str | None):
    """(pm25, pm10, condición, fuente, aviso).

    RM: pronóstico y estaciones del boletín (como antes). Otras regiones: aire observado más reciente de la
    región del lugar (src.datos.series). `aviso` es True solo si el lugar está fuera de la RM y no hubo datos.
    """
    lat, lon = sel.get("lat"), sel.get("lon")
    coords = (lat, lon) if lat is not None and lon is not None else bitacora._resolver_coords(
        {"comuna_lugar": sel.get("nombre", "")})
    region = aire_regional.region_del_lugar(*coords) if coords else None
    region = region or region_barra  # lugar sin ubicación: se usa la región de la barra superior
    if region and lugares.region_de(region) != "metropolitana":
        ctx_reg = aire_regional.contexto(region, coords)
        if ctx_reg:
            return ctx_reg["pm25"], ctx_reg["pm10"], ctx_reg["condicion"], ctx_reg["fuente"], False
    return (*_resolver_aire_contexto(escenario, sel.get("nombre")), lugares.fuera_de_rm(sel))


layout = html.Div(
    id="bit-root",
    className="bl us-page",
    **{"data-theme": "light"},
    children=[
        dcc.Store(id="bit-session", storage_type="local"),
        dcc.Store(id="bit-refresh", data=0),
        dcc.Store(id="bit-cal-mes"),
        html.Header([
            html.Div([
                html.P("Registro personal · Exposición y altitud", className="bl-kicker"),
                html.H1("Mi bitácora y rutas", className="bl-brand"),
            ]),
            comp_mascota_reactiva(
                condicion="Bueno",
                frase_personalizada=f"{NOMBRE_MASCOTA} descuenta partículas según la altitud de tu ruta.",
            ),
        ], className="bl-top"),
        html.Div(id="bit-auth-area"),
        html.Div(id="bit-workspace", style={"display": "none"}, children=[
            html.Div(className="us-session-bar us-section", children=[
                html.Div(id="bit-user-banner"),
                html.Button("Cerrar sesión", id="bit-logout-btn", n_clicks=0, className="us-btn-ghost"),
            ]),
            html.Div(className="us-two-col", children=[
                html.Div(className="us-form-block", children=[
                    html.H2("Registrar salida", className="us-section-title"),
                    html.P("La altitud descuenta partículas respecto al fondo del valle.", className="us-section-meta"),
                    html.Div(className="us-form-row", style={"marginTop": "12px"}, children=[
                        html.Div([
                            html.Label("Actividad", className="us-label"),
                            dcc.Dropdown(
                                id="bit-actividad",
                                options=[{"label": k, "value": k} for k in PERFILES_ACTIVIDAD],
                                value="Trekking",
                                clearable=False,
                            ),
                        ]),
                        html.Div([
                            html.Label("Fecha", className="us-label"),
                            dcc.DatePickerSingle(
                                id="bit-fecha",
                                date=hoy_local().isoformat(),
                                display_format="DD/MM/YYYY",
                            ),
                        ]),
                    ]),
                    html.Label("Comuna, cerro o parque", className="us-label"),
                    dcc.Dropdown(
                        id="bit-lugar",
                        options=[],
                        value=None,
                        placeholder="Escribe y elige: Cerro Pochoco, Parque Araucano, Las Condes…",
                        searchable=True,
                        clearable=True,
                    ),
                    html.Div(id="bit-lugar-hint", className="bl-note", style={"margin": "4px 0 10px"}),
                    html.Div(className="us-form-row", children=[
                        html.Div([
                            html.Label("Duración (min)", className="us-label"),
                            dcc.Input(id="bit-duracion", type="number", value=90, min=5, max=1440, className="us-input"),
                        ]),
                        html.Div([
                            html.Label("Distancia (km)", className="us-label"),
                            dcc.Input(id="bit-distancia", type="number", value=6.5, min=0.1, step=0.1, className="us-input"),
                        ]),
                        html.Div([
                            html.Label("Altitud máx. (m)", className="us-label"),
                            dcc.Input(id="bit-altitud", type="number", placeholder="Ej. 1650", min=0, max=6500, className="us-input"),
                        ]),
                    ]),
                    html.Label("Escenario de referencia del aire", className="us-label"),
                    dcc.Dropdown(
                        id="bit-escenario",
                        options=_opciones_escenario(),
                        value="__activo__",
                        clearable=False,
                        style={"marginBottom": "10px"},
                    ),
                    html.Div(id="bit-preview-dosis"),
                    html.Label("Notas de ruta", className="us-label"),
                    dcc.Textarea(
                        id="bit-notas",
                        placeholder="Sensación térmica, viento en cumbre, ritmo...",
                        className="us-textarea",
                    ),
                    html.Button("Guardar en mi bitácora", id="bit-save-btn", n_clicks=0, className="us-btn-primary"),
                    html.Div(id="bit-save-msg", style={"marginTop": "8px"}),
                ]),
                html.Div(className="us-section", children=[
                    html.Div(className="us-section-head", children=[
                        html.H2("Historial de salidas", className="us-section-title"),
                        html.Span(id="bit-count-label", className="us-section-meta"),
                    ]),
                    html.Div(id="bit-lista-registros"),
                ]),
            ]),
            html.Div(className="us-two-col", children=[
                html.Div(className="us-section", children=[
                    html.Div(className="us-section-head", children=[
                        html.H2("Mi constancia", className="us-section-title"),
                        html.Div(className="cal-nav", children=[
                            html.Button("‹", id="bit-cal-prev", n_clicks=0, className="us-btn-ghost", **{"aria-label": "Mes anterior"}),
                            html.Span(id="bit-cal-titulo", className="us-section-meta"),
                            html.Button("›", id="bit-cal-next", n_clicks=0, className="us-btn-ghost", **{"aria-label": "Mes siguiente"}),
                        ]),
                    ]),
                    html.Div(id="bit-calendario"),
                ]),
                html.Div(className="us-section", children=[
                    html.Div(className="us-section-head", children=[
                        html.H2("Mis lugares", className="us-section-title"),
                        html.Span("Tamaño = número de visitas", className="us-section-meta"),
                    ]),
                    html.Div(id="bit-mapa"),
                ]),
            ]),
        ]),
    ],
)


clientside_callback(
    """
    function(currentTheme) {
        const theme = (currentTheme === 'dark' || currentTheme === 'light') ? currentTheme : 'light';
        document.documentElement.setAttribute('data-theme', theme);
        return theme;
    }
    """,
    Output("bit-root", "data-theme", allow_duplicate=True),
    Input("theme", "data"),
    prevent_initial_call="initial_duplicate",
)


@callback(
    Output("bit-auth-area", "children"),
    Output("bit-workspace", "style"),
    Output("bit-user-banner", "children"),
    Input("bit-session", "data"),
)
def _render_sesion(session):
    if isinstance(session, dict) and session.get("usuario"):
        banner = html.Div([
            html.Strong(session.get("nombre", session["usuario"])),
            html.Span(f" · @{session['usuario']}", className="us-section-meta"),
        ])
        return html.Div(), {"display": "block"}, banner

    auth_ui = html.Div(className="us-two-col", children=[
        html.Div(className="us-form-block", children=[
            html.H2("Iniciar sesión", className="us-section-title"),
            html.Label("Usuario", className="us-label", style={"marginTop": "10px"}),
            dcc.Input(id="bit-login-user", type="text", placeholder="tu_usuario", className="us-input"),
            html.Label("Contraseña", className="us-label"),
            dcc.Input(id="bit-login-pass", type="password", placeholder="••••", className="us-input"),
            html.Button("Entrar", id="bit-login-btn", n_clicks=0, className="us-btn-primary"),
            html.Div(id="bit-login-msg", style={"marginTop": "8px"}),
        ]),
        html.Div(className="us-form-block", children=[
            html.H2("Crear cuenta local", className="us-section-title"),
            html.Label("Nombre visible", className="us-label", style={"marginTop": "10px"}),
            dcc.Input(id="bit-reg-name", type="text", placeholder="Ej. Juan Pablo", className="us-input"),
            html.Label("Usuario (mín. 3 caracteres alfanuméricos)", className="us-label"),
            dcc.Input(id="bit-reg-user", type="text", placeholder="jpow", className="us-input"),
            html.Label("Contraseña (mín. 4 caracteres)", className="us-label"),
            dcc.Input(id="bit-reg-pass", type="password", placeholder="••••", className="us-input"),
            html.Button("Registrar cuenta", id="bit-reg-btn", n_clicks=0, className="us-btn-secondary"),
            html.Div(id="bit-reg-msg", style={"marginTop": "8px"}),
        ]),
    ])
    return auth_ui, {"display": "none"}, ""


@callback(
    Output("bit-session", "data", allow_duplicate=True),
    Output("bit-login-msg", "children"),
    Input("bit-login-btn", "n_clicks"),
    State("bit-login-user", "value"),
    State("bit-login-pass", "value"),
    prevent_initial_call=True,
)
def _login(n, user, pwd):
    if not n:
        raise PreventUpdate
    ok, msg, ses = bitacora.autenticar_usuario(user, pwd)
    if not ok:
        return dash.no_update, html.P(msg, className="bl-note", style={"color": "#bf3b3b"})
    return ses, ""


@callback(
    Output("bit-session", "data", allow_duplicate=True),
    Output("bit-reg-msg", "children"),
    Input("bit-reg-btn", "n_clicks"),
    State("bit-reg-user", "value"),
    State("bit-reg-name", "value"),
    State("bit-reg-pass", "value"),
    prevent_initial_call=True,
)
def _register(n, user, name, pwd):
    if not n:
        raise PreventUpdate
    ok, msg = bitacora.registrar_usuario(user, name, pwd)
    if not ok:
        return dash.no_update, html.P(msg, className="bl-note", style={"color": "#bf3b3b"})
    _, _, ses = bitacora.autenticar_usuario(user, pwd)
    return ses, ""


@callback(
    Output("bit-session", "data", allow_duplicate=True),
    Input("bit-logout-btn", "n_clicks"),
    prevent_initial_call=True,
)
def _logout(n):
    if not n:
        raise PreventUpdate


def _opcion_lugar(l: dict, consulta: str) -> dict:
    det = lugares.detalle_region(l)
    op = {"label": f"{l['nombre']} · {l['tipo']}" + (f" · {det}" if det else ""), "value": lugares.codificar(l)}
    if consulta:
        op["search"] = consulta  # el filtro del Dropdown no debe ocultar resultados que vienen del servidor
    return op


@callback(
    Output("bit-lugar", "options"),
    Output("bit-lugar-hint", "children"),
    Input("bit-lugar", "search_value"),
    Input("region-select", "value"),  # selector de región de la barra superior (src/ui/layout.py)
    State("bit-lugar", "value"),
)
def _buscar_lugar(consulta, region_nombre, actual):
    region = lugares.region_de(region_nombre)  # «Región de Valparaíso» -> "valparaiso"
    consulta = (consulta or "").strip()
    resultados, estado = lugares.buscar(consulta, region=region)
    opciones = [_opcion_lugar(l, consulta) for l in resultados]
    if len(consulta) >= 2:  # permite usar el texto tal cual (sin ubicación exacta, p. ej. sin internet)
        opciones.append({"label": f"Usar «{consulta}» (ubicación aproximada)",
                         "value": lugares.codificar({"nombre": consulta}), "search": consulta})
    if actual and all(o["value"] != actual for o in opciones):
        opciones.insert(0, {"label": lugares.decodificar(actual)["nombre"], "value": actual})
    if estado == "sin_conexion":
        hint = "Sin conexión a OpenStreetMap: se muestran solo comunas y lugares del catálogo local."
    elif region and not lugares.comunas_con_region():
        hint = "No pude leer la región de las comunas del GeoJSON: no se priorizan por la región de la barra superior."
    else:
        hint = "Comunas y lugares del catálogo; búsqueda en línea © colaboradores de OpenStreetMap."
    return opciones, hint


@callback(
    Output("bit-preview-dosis", "children"),
    Input("bit-actividad", "value"),
    Input("bit-lugar", "value"),
    Input("bit-duracion", "value"),
    Input("bit-distancia", "value"),
    Input("bit-altitud", "value"),
    Input("bit-escenario", "value"),
    State("region-select", "value"),
)
def _preview_exposicion(act, lugar, dur, dist, alt, esc, region_barra):
    sel = lugares.decodificar(lugar)
    lugar = sel["nombre"]
    pm25_ref, pm10_ref, cond_ref, fuente_txt, aviso = _aire_para(sel, esc, region_barra)
    exp = estimar_exposicion(
        actividad=act or "Trekking",
        pm25_base=pm25_ref,
        pm10_base=pm10_ref,
        condicion=cond_ref,
        duracion_min=float(dur) if dur else None,
        distancia_km=float(dist) if dist else None,
        altitud_m=float(alt) if alt else None,
        comuna_lugar=lugar or "",
    )
    return html.Div(className="us-dose-callout", children=[
        html.Div(
            f"Estimación: {exp.pm25_inhalado_ug:g} µg MP2,5 inhalados · Aire {exp.pureza_relativa_pct:.0f}% más limpio que el fondo",
            className="us-dose-figure",
        ),
        html.Div(
            f"Altitud estimada: {exp.altitud_m:.0f} m · Condición base: {cond_ref} ({fuente_txt})",
            className="us-dose-context",
        ),
        *([html.Div(
            "Este lugar está fuera de la Región Metropolitana y no hay datos de aire de su región: "
            "se usa la referencia de la RM, así que la dosis es solo orientativa.",
            className="us-dose-context",
        )] if aviso else []),
    ])


@callback(
    Output("bit-save-msg", "children"),
    Output("bit-refresh", "data"),
    Input("bit-save-btn", "n_clicks"),
    State("bit-session", "data"),
    State("bit-fecha", "date"),
    State("bit-lugar", "value"),
    State("bit-actividad", "value"),
    State("bit-duracion", "value"),
    State("bit-distancia", "value"),
    State("bit-altitud", "value"),
    State("bit-escenario", "value"),
    State("bit-notas", "value"),
    State("bit-refresh", "data"),
    State("region-select", "value"),
    prevent_initial_call=True,
)
def _guardar_salida(n, session, fecha, lugar, act, dur, dist, alt, esc, notas, ref, region_barra):
    if not n or not isinstance(session, dict) or not session.get("usuario"):
        raise PreventUpdate
    sel = lugares.decodificar(lugar)
    lugar = sel["nombre"]
    pm25_ref, pm10_ref, cond_ref, fuente_txt, aviso = _aire_para(sel, esc, region_barra)
    ok, msg = bitacora.agregar_registro(
        usuario=session["usuario"],
        fecha=fecha,
        comuna_lugar=lugar,
        actividad=act,
        notas=notas,
        duracion_min=dur,
        distancia_km=dist,
        altitud_m=alt,
        pm25_ref=pm25_ref,
        pm10_ref=pm10_ref,
        condicion_ref=cond_ref,
        fuente_aire=fuente_txt + (" · referencia RM (lugar fuera de la RM)" if aviso else ""),
        lat=sel["lat"],
        lon=sel["lon"],
    )
    if not ok:
        return html.P(msg, className="bl-note", style={"color": "#bf3b3b"}), dash.no_update
    return html.Div(f"{NOMBRE_MASCOTA}: salida registrada. {msg}", className="duo-celebrate-banner"), (ref or 0) + 1


@callback(
    Output("bit-refresh", "data", allow_duplicate=True),
    Input({"type": "bit-del", "id": ALL}, "n_clicks"),
    State("bit-session", "data"),
    State("bit-refresh", "data"),
    prevent_initial_call=True,
)
def _borrar_salida(clicks, session, ref):
    if not any(clicks or []) or not isinstance(ctx.triggered_id, dict):
        raise PreventUpdate
    if not isinstance(session, dict) or not session.get("usuario"):
        raise PreventUpdate
    bitacora.eliminar_registro(session["usuario"], ctx.triggered_id["id"])
    return (ref or 0) + 1


@callback(
    Output("bit-lista-registros", "children"),
    Output("bit-count-label", "children"),
    Input("bit-session", "data"),
    Input("bit-refresh", "data"),
)
def _listar_salidas(session, _):
    if not isinstance(session, dict) or not session.get("usuario"):
        return html.P("Inicia sesión para ver tus salidas.", className="bl-note"), ""
    regs = bitacora.listar_registros(session["usuario"])
    if not regs:
        return html.P("Aún no tienes rutas registradas. Guarda tu primera salida a la izquierda.", className="bl-note"), "0 salidas"

    filas = []
    for r in regs:
        dist_txt = f" · {r['distancia_km']:g} km" if r.get("distancia_km") else ""
        filas.append(html.Div(className="us-log-row", children=[
            html.Div(className="us-log-top", children=[
                html.Div([
                    html.Span(r.get("actividad", "Ruta"), className="us-log-act"),
                    html.Span(r.get("comuna_lugar", ""), className="us-log-title"),
                ]),
                html.Span(r.get("fecha", ""), className="us-log-date"),
            ]),
            html.Div(
                f"{r.get('duracion_min', 0):g} min{dist_txt} · {r.get('altitud_m', 0):g} m s. n. m. "
                f"(+{r.get('pureza_relativa_pct', 0):.0f}% pureza) · {r.get('pm25_inhalado_ug', 0):g} µg MP2,5",
                className="us-log-dose",
            ),
            html.Div(className="us-log-sub", children=[
                html.Span(r.get("notas") or r.get("fuente_aire", ""), className="bl-note"),
                html.Button(
                    "Eliminar",
                    id={"type": "bit-del", "id": r["id"]},
                    n_clicks=0,
                    className="us-btn-del",
                ),
            ]),
        ]))
    return filas, f"{len(regs)} salida{'s' if len(regs) != 1 else ''}"

@callback(
    Output("bit-cal-mes", "data"),
    Input("bit-cal-prev", "n_clicks"),
    Input("bit-cal-next", "n_clicks"),
    State("bit-cal-mes", "data"),
)
def _navegar_mes(_prev, _next, actual):
    hoy = hoy_local()
    anio, mes = (actual["anio"], actual["mes"]) if isinstance(actual, dict) else (hoy.year, hoy.month)
    if ctx.triggered_id == "bit-cal-prev":
        anio, mes = (anio - 1, 12) if mes == 1 else (anio, mes - 1)
    elif ctx.triggered_id == "bit-cal-next":
        anio, mes = (anio + 1, 1) if mes == 12 else (anio, mes + 1)
    return {"anio": anio, "mes": mes}


@callback(
    Output("bit-calendario", "children"),
    Output("bit-cal-titulo", "children"),
    Input("bit-session", "data"),
    Input("bit-refresh", "data"),
    Input("bit-cal-mes", "data"),
)
def _render_calendario(session, _, cal):
    if not isinstance(session, dict) or not session.get("usuario") or not isinstance(cal, dict):
        raise PreventUpdate
    anio, mes = cal["anio"], cal["mes"]
    return _calendario(session["usuario"], anio, mes), f"{MESES[mes].capitalize()} {anio}"


@callback(
    Output("bit-mapa", "children"),
    Input("bit-session", "data"),
    Input("bit-refresh", "data"),
    Input("theme", "data"),
)
def _render_mapa(session, _, tema):
    if not isinstance(session, dict) or not session.get("usuario"):
        raise PreventUpdate
    return _mapa_lugares(session["usuario"], tema)

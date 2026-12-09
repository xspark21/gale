"""Página de cuenta y bitácora personal para trekking, caminatas y trotes."""
from __future__ import annotations

import dash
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
from src.dominio import bitacora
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


layout = html.Div(
    id="bit-root",
    className="bl us-page",
    **{"data-theme": "light"},
    children=[
        dcc.Store(id="bit-session", storage_type="local"),
        dcc.Store(id="bit-refresh", data=0),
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
                    dcc.Input(
                        id="bit-lugar",
                        type="text",
                        placeholder="Ej. Cerro Pochoco, Lo Barnechea",
                        className="us-input",
                    ),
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


@callback(
    Output("bit-preview-dosis", "children"),
    Input("bit-actividad", "value"),
    Input("bit-lugar", "value"),
    Input("bit-duracion", "value"),
    Input("bit-distancia", "value"),
    Input("bit-altitud", "value"),
    Input("bit-escenario", "value"),
)
def _preview_exposicion(act, lugar, dur, dist, alt, esc):
    pm25_ref, pm10_ref, cond_ref, fuente_txt = _resolver_aire_contexto(esc, lugar)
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
    prevent_initial_call=True,
)
def _guardar_salida(n, session, fecha, lugar, act, dur, dist, alt, esc, notas, ref):
    if not n or not isinstance(session, dict) or not session.get("usuario"):
        raise PreventUpdate
    pm25_ref, pm10_ref, cond_ref, fuente_txt = _resolver_aire_contexto(esc, lugar)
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
        fuente_aire=fuente_txt,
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
from __future__ import annotations

import calendar
from datetime import date
from itertools import groupby

from dash import dcc, html

from src.dominio import bitacora, lugares
from src.dominio import interpretacion as interp
from src.dominio.aire_salidas import GUIA_PM25
from src.dominio.exposicion import PERFILES_ACTIVIDAD, ResultadoExposicion
from src.dominio.gec import CONDICIONES
from src.dominio.hora import hoy_local
from src.ui.components import ETIQUETAS_DROPDOWN
from src.ui.estado import tile
from src.ui.iconos import boton, icono

MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre")
MESES_CORTOS = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sept", "oct", "nov", "dic")
DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
DIAS_CORTOS = ("lun", "mar", "mié", "jue", "vie", "sáb", "dom")
ICONO_ACTIVIDAD = {"Caminata": "caminar", "Trekking": "montana", "Trote": "correr"}
PLURAL = {"Caminata": "caminatas", "Trekking": "trekkings", "Trote": "trotes"}
FILTROS_ACTIVIDAD = (("todas", "Todas"), *((a, a) for a in PERFILES_ACTIVIDAD))


def cifra(v: float | None, d: int = 1) -> str:
    s = f"{v or 0:,.{d}f}"
    if d and s.endswith("." + "0" * d):
        s = s[: -(d + 1)]
    return s.translate(str.maketrans(",.", ".,"))


def duracion(minutos: float | None) -> str:
    h, m = divmod(int(round(minutos or 0)), 60)
    return f"{h} h {m} min" if h and m else f"{h} h" if h else f"{m} min"


def fecha_corta(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{DIAS_CORTOS[d.weekday()]} {d.day} {MESES_CORTOS[d.month - 1]}"


def fecha_larga(iso: str) -> str:
    d = date.fromisoformat(iso)
    texto = f"{DIAS[d.weekday()]} {d.day} de {MESES[d.month - 1]}"
    return texto if d.year == hoy_local().year else f"{texto} de {d.year}"


def _plural(n: int, uno: str, varios: str) -> str:
    return f"{n} {uno if n == 1 else varios}"


def _c(cond: str | None) -> str:
    return f"c-{cond.lower()}" if cond else ""


def acceso() -> html.Div:
    return html.Div(id="bit-acceso", className="acceso", hidden=True, children=html.Div(className="acceso-caja", children=[
        icono("montana", "acceso-ico"),
        html.H1("Mi bitácora", className="acceso-titulo"),
        html.P("Anota tus caminatas, trekkings y trotes, y mira cuánto MP2,5 respiraste en cada salida.",
               className="acceso-lema"),
        html.Div([
            html.Button("Entrar", id="bit-tab-entrar", className="seg on", n_clicks=0, type="button"),
            html.Button("Crear cuenta", id="bit-tab-crear", className="seg", n_clicks=0, type="button"),
        ], className="seg-group acceso-seg", role="tablist"),
        html.Div(id="bit-entrar", className="acceso-form", children=[
            dcc.Input(id="bit-login-user", type="text", placeholder="Usuario", className="us-input", autoComplete="username",
                      n_submit=0),
            dcc.Input(id="bit-login-pass", type="password", placeholder="Contraseña", className="us-input",
                      autoComplete="current-password", n_submit=0),
            html.Div(id="bit-login-msg"),
            html.Button("Entrar", id="bit-login-btn", n_clicks=0, className="us-btn-primary", type="button"),
        ]),
        html.Div(id="bit-crear", className="acceso-form", hidden=True, children=[
            dcc.Input(id="bit-reg-name", type="text", placeholder="Tu nombre", className="us-input", n_submit=0),
            dcc.Input(id="bit-reg-user", type="text", placeholder="Usuario (letras y números, mín. 3)",
                      className="us-input", autoComplete="username", n_submit=0),
            dcc.Input(id="bit-reg-pass", type="password", placeholder="Contraseña (mín. 4 caracteres)",
                      className="us-input", autoComplete="new-password", n_submit=0),
            html.Div(id="bit-reg-msg"),
            html.Button("Crear cuenta", id="bit-reg-btn", n_clicks=0, className="us-btn-primary", type="button"),
        ]),
        html.Ul([
            html.Li([icono("calendario"), "Tu racha, tus horas y tus kilómetros de cada mes"]),
            html.Li([icono("pulmones"), "El MP2,5 que respiraste, con el aire medido cerca del lugar"]),
            html.Li([icono("mapa"), "El mapa de los lugares donde sales"]),
        ], className="acceso-puntos"),
    ]))


def resumen_mes(todos: list[dict], del_mes: list[dict], mes: int) -> html.Div:
    r = bitacora.resumen(del_mes)
    racha, mejor = bitacora.racha_actual(todos), bitacora.mejor_racha(todos)
    nombre = MESES[mes - 1]
    if r["n"]:
        acts = ", ".join(_plural(n, a.lower(), PLURAL[a]) for a, n in r["actividades"].most_common() if a in PLURAL)
        salidas = f"En {nombre}: {acts}."
        tiempo = f"Promedio de {duracion(r['minutos'] / r['n'])} por salida."
    else:
        salidas = tiempo = f"No registraste salidas en {nombre}."
    valle = r["pm25"] + r["evitado"]
    if r["evitado"]:
        altura = (f"En el fondo del valle (hasta 650 m) habrías respirado unos {cifra(valle, 0)} µg con el mismo aire: "
                  f"la altura te ahorró un {r['evitado'] / valle * 100:.0f} %, según la estimación.")
    elif r["n"]:
        altura = "Ninguna salida del mes pasó de 650 m, la cota desde la que Gale descuenta por altura."
    else:
        altura = salidas
    tiles = [
        tile("llama", _plural(racha, "día", "días"), "racha actual",
             f"Días seguidos con al menos una salida hasta hoy (si hoy aún no sales, hasta ayer). "
             f"Tu mejor racha: {_plural(mejor, 'día', 'días')}.",
             cls="is-activo" if racha else ""),
        tile("calendario", str(r["n"]), f"{'salida' if r['n'] == 1 else 'salidas'} en {_plural(r['dias'], 'día', 'días')}",
             salidas),
        tile("reloj", duracion(r["minutos"]), "en movimiento", tiempo),
        tile("ruta", f"{cifra(r['km'])} km", "recorridos",
             f"Suma de las salidas con distancia anotada: {r['con_km']} de {r['n']}." if r["n"] else salidas),
        tile("pulmones", f"{cifra(r['pm25'], 0)} µg", "MP2,5 respirado",
             "Se estima con el aire medido cerca del lugar, el aire que mueves según la actividad y la duración, "
             "y la altura del lugar."),
        tile("montana", f"{cifra(r['evitado'], 0)} µg", "menos por la altura", altura,
             cls="is-activo" if r["evitado"] else ""),
    ]
    return html.Div(tiles, className="mosaico bit-mosaico")


def calendario(regs: list[dict], año: int, mes: int, dia_sel: str | None) -> html.Div:
    datos = bitacora.datos_calendario(regs, año, mes)
    hoy = hoy_local()
    celdas = [html.Span(d, className="cal-cab") for d in "LMXJVSD"]
    for semana in calendar.monthcalendar(año, mes):
        for d in semana:
            if d == 0:
                celdas.append(html.Span())
                continue
            f = date(año, mes, d)
            iso, info = f.isoformat(), datos.get(d)
            cls = "cal-dia" + (" hoy" if f == hoy else "") + (" sel" if iso == dia_sel else "")
            if info:
                titulo = (f"{fecha_larga(iso).capitalize()}: {_plural(info['n'], 'salida', 'salidas')} · "
                          f"{duracion(info['min'])} · {cifra(info['pm25'], 0)} µg de MP2,5")
                celdas.append(html.Button(d, id={"type": "bit-dia", "fecha": iso}, n_clicks=0, type="button",
                                          className=f"{cls} n{min(info['n'], 3)}", title=titulo))
            elif f <= hoy:
                celdas.append(html.Button(d, id={"type": "bit-dia-libre", "fecha": iso}, n_clicks=0, type="button",
                                          className=f"{cls} libre", title=f"Registrar una salida el {fecha_larga(iso)}"))
            else:
                celdas.append(html.Span(d, className=f"{cls} futuro"))
    return html.Div(celdas, className="cal", role="grid")


def _fila(r: dict) -> html.Details:
    act = r.get("actividad") or "Caminata"
    pm25 = r.get("pm25_inhalado_ug") or 0.0
    pct = r.get("pureza_relativa_pct") or 0
    alt = r.get("altitud_m") or 0
    datos = [fecha_corta(r["fecha"]), duracion(r.get("duracion_min"))]
    if r.get("distancia_km"):
        datos.append(f"{cifra(r['distancia_km'])} km")
    datos.append(f"{cifra(alt, 0)} m")
    attrs = {"data-id": r["id"], "data-lugar": lugares.codificar({"nombre": r["comuna_lugar"]})}
    coords = bitacora.coordenadas_de(r)
    if coords:
        attrs |= {"data-lat": f"{coords[0]:.5f}", "data-lon": f"{coords[1]:.5f}",
                  "data-lugar": lugares.codificar({"nombre": r["comuna_lugar"], "lat": coords[0], "lon": coords[1]})}
    cond = r.get("condicion_aire")
    detalle = [
        html.P(r["notas"], className="salida-notas") if r.get("notas") else None,
        html.P(f"{fecha_larga(r['fecha']).capitalize()}. {act} de {duracion(r.get('duracion_min'))}"
               + (f", {cifra(r['distancia_km'])} km" if r.get("distancia_km") else "") + "."),
        html.P(f"Respiraste unos {cifra(pm25)} µg de MP2,5."),
        html.P(f"A {cifra(alt, 0)} m se estima un {pct:.0f} % menos de MP2,5 que en el fondo del valle."
               if pct else f"A {cifra(alt, 0)} m: cota de valle, la altura no descuenta nada."),
        html.P(f"Aire de referencia: {interp.NOMBRES.get(cond, cond or 'sin dato')} · {r.get('fuente_aire') or ''}",
               className="salida-fuente"),
        html.Div([
            html.Button([icono("mapa"), "Ver en el mapa"], className="chip-accion", type="button",
                        **{"data-bit": "ver"}) if coords else None,
            html.Button([icono("repetir"), "Repetir"], className="chip-accion", type="button",
                        title="Registrar otra salida igual, con fecha de hoy", **{"data-bit": "repetir"}),
            html.Button(icono("basura"), className="chip-accion is-peligro solo-ico", type="button",
                        title="Eliminar (se puede deshacer)", **{"data-bit": "borrar", "aria-label": "Eliminar"}),
        ], className="salida-acciones"),
    ]
    return html.Details([
        html.Summary([
            icono(ICONO_ACTIVIDAD.get(act, "caminar"), "salida-ico"),
            html.Span([html.Span(r["comuna_lugar"], className="salida-lugar"),
                       html.Span(" · ".join(datos), className="salida-datos")], className="salida-txt"),
            html.Span([html.Span(cifra(pm25)), html.Small("µg")], className=f"salida-dosis {_c(cond)}",
                      title=f"MP2,5 respirado · aire {interp.NOMBRES.get(cond, cond or 'sin dato').lower()}"),
        ], className="salida-cab", title="Clic: detalle · clic derecho: opciones"),
        html.Div(detalle, className="salida-cuerpo"),
    ], className="salida", **attrs)


def lista(regs: list[dict], por_mes: bool, vacio: str) -> html.Div:
    if not regs:
        return html.P(vacio, className="bit-vacio")
    if not por_mes:
        return html.Div([_fila(r) for r in regs], className="salidas")
    grupos = []
    for clave, filas in groupby(regs, key=lambda r: r["fecha"][:7]):
        año, mes = int(clave[:4]), int(clave[5:7])
        grupos += [html.H4(f"{MESES[mes - 1].capitalize()} {año}", className="salidas-mes"),
                   html.Div([_fila(r) for r in filas], className="salidas")]
    return html.Div(grupos)


def bienvenida() -> html.Div:
    return html.Div(className="bit-bienvenida", children=[
        html.H3("Registra tu primera salida"),
        html.P("Elige la actividad, el lugar y cuánto duró. Gale estima el MP2,5 que respiraste con el aire medido "
               "cerca y descuenta lo que la altura limpia."),
        html.Button([icono("mas"), "Nueva salida", html.Kbd("N")], className="us-btn-primary btn-con-ico",
                    type="button", **{"data-bit": "nueva"}),
        html.P("También puedes hacer clic en un día del calendario o clic derecho en el mapa.", className="bl-note"),
    ])


def activos(filtro: dict, nombres: dict[str, str]) -> list:
    out = []
    if filtro.get("dia"):
        out.append(("dia", icono("calendario"), fecha_larga(filtro["dia"]).capitalize()))
    if filtro.get("lugar"):
        out.append(("lugar", icono("pin"), nombres.get(filtro["lugar"], "Lugar")))
    return [html.Button([ico, html.Span(t), icono("cerrar", "quitar")], className="filtro-activo", type="button",
                        title="Quitar este filtro", **{"data-bit": "quitar", "data-filtro": k}) for k, ico, t in out]


def ficha_lugar(p: dict, regs: list[dict]) -> list:
    propias = [r for r in regs if bitacora.clave_lugar(r.get("comuna_lugar")) == p["clave"]]
    pm25 = sum(r.get("pm25_inhalado_ug") or 0.0 for r in propias)
    cod = lugares.codificar({"nombre": p["lugar"], "lat": p["lat"], "lon": p["lon"]})
    return [
        html.Div([
            html.Div([icono("pin", "ficha-ico"), html.Div([
                html.H3(p["lugar"], className="ficha-titulo"),
                html.P(f"{_plural(p['visitas'], 'visita', 'visitas')} · la última el {fecha_larga(p['ultima'])}",
                       className="ficha-sub"),
            ])], className="ficha-nombre"),
            boton("cerrar", "Cerrar (Esc)", **{"data-bit": "quitar", "data-filtro": "lugar"}),
        ], className="ficha-cab"),
        html.Div([html.Span(p["actividades"]), html.Span(f"hasta {cifra(p['altitud'], 0)} m"),
                  html.Span(f"{cifra(pm25, 0)} µg de MP2,5 en total")], className="ficha-cifras"),
        html.P("La lista de la izquierda muestra solo las salidas de este lugar.", className="bl-note"),
        html.Div([
            html.Button([icono("mas"), "Otra salida aquí"], className="chip-accion is-principal", type="button",
                        **{"data-bit": "registrar", "data-lugar": cod}),
            html.Button([icono("centrar"), "Acercar"], className="chip-accion", type="button",
                        **{"data-bit": "volar", "data-lat": f"{p['lat']:.5f}", "data-lon": f"{p['lon']:.5f}"}),
        ], className="ficha-acciones"),
    ]


def leyenda(puntos: list[dict], sin_ubicar: list[str]) -> list:
    if not puntos:
        return []
    out = [html.Div(_plural(len(puntos), "lugar", "lugares"), className="ley-titulo"),
           html.Div("El tamaño crece con las visitas.", className="ley-texto")]
    if sin_ubicar:
        out.append(html.Details([
            html.Summary(f"{_plural(len(sin_ubicar), 'lugar', 'lugares')} sin ubicar"),
            html.P("Sin ubicación en el mapa: " + ", ".join(sin_ubicar[:6]) + ("…" if len(sin_ubicar) > 6 else "")
                   + ". Al registrar, elige el lugar de la lista o haz clic en el mapa."),
        ], className="ley-nota"))
    return out


def leyenda_rutas(n: int, fuente: str) -> list:
    if not n:
        return []
    return [html.Div(_plural(n, "ruta", "rutas"), className="ley-titulo"),
            html.Div("Toca una ruta o su inicio para ver el detalle.", className="ley-texto"),
            html.Div(fuente.split(" · ")[0], className="ley-texto")]


def formulario() -> html.Div:
    hoy = hoy_local()
    return html.Div(id="bit-form", className="hoja bit-hoja", hidden=True, role="dialog",
                    **{"aria-label": "Nueva salida"}, children=[
        html.Div([html.H2("Nueva salida", className="hoja-titulo"),
                  boton("cerrar", "Cerrar (Esc)", id="bit-form-cerrar", n_clicks=0)], className="hoja-cab"),
        dcc.RadioItems(id="bit-actividad", value="Trekking", className="act-elegir", labelClassName="act-op",
                       options=[{"label": html.Span([icono(ICONO_ACTIVIDAD[a]), html.Span(a)], className="act-cara",
                                                    title=PERFILES_ACTIVIDAD[a]["descripcion"]), "value": a}
                                for a in PERFILES_ACTIVIDAD]),
        html.Div(className="campo", children=[
            html.Label("Fecha", className="us-label"),
            html.Div([
                dcc.DatePickerSingle(id="bit-fecha", date=hoy.isoformat(), display_format="DD/MM/YYYY",
                                     max_date_allowed=hoy.isoformat(), first_day_of_week=1, clearable=False),
                html.Button("Hoy", id="bit-hoy", className="chip", n_clicks=0, type="button"),
                html.Button("Ayer", id="bit-ayer", className="chip", n_clicks=0, type="button"),
            ], className="fecha-fila"),
        ]),
        html.Div(className="campo", children=[
            html.Label("Lugar", className="us-label"),
            dcc.Dropdown(labels=ETIQUETAS_DROPDOWN, id="bit-lugar", options=[], value=None, searchable=True,
                         clearable=True, placeholder="Cerro, parque o comuna", maxHeight=320),
            html.P(id="bit-lugar-hint", className="bl-note"),
        ]),
        html.Div(className="us-form-row", children=[
            html.Div([html.Label("Duración (min)", className="us-label"),
                      dcc.Input(id="bit-duracion", type="number", value=90, min=5, max=1440, className="us-input",
                                inputMode="numeric")]),
            html.Div([html.Label("Distancia (km)", className="us-label"),
                      dcc.Input(id="bit-distancia", type="number", min=0.1, step=0.1, className="us-input",
                                placeholder="—", inputMode="decimal")]),
            html.Div([html.Label("Altura máx. (m)", className="us-label"),
                      dcc.Input(id="bit-altitud", type="number", min=0, max=6500, className="us-input",
                                placeholder="—", inputMode="numeric")]),
        ]),
        html.Div(id="bit-preview"),
        html.Label("Notas", className="us-label"),
        dcc.Textarea(id="bit-notas", placeholder="Viento en la cumbre, ritmo, cómo te sentiste…", className="us-textarea"),
        html.Div(id="bit-save-msg"),
        html.Button([html.Span("Guardar salida"), html.Kbd("Ctrl ↵")], id="bit-save-btn", n_clicks=0,
                    className="us-btn-primary btn-con-ico", type="button"),
    ])


def estimacion(exp: ResultadoExposicion, aire: dict, fecha: str | None) -> html.Div:
    chips = [f"{cifra(exp.altitud_m, 0)} m" + (" estimados" if exp.altitud_es_defecto else ""),
             duracion(exp.duracion_min) + (" según la distancia" if exp.duracion_es_defecto else "")]
    if exp.pureza_relativa_pct:
        chips.append(f"−{exp.pureza_relativa_pct} % por la altura")
    pasado = bool(fecha) and fecha[:10] != hoy_local().isoformat()
    return html.Div(className="estim", children=[
        html.Div([html.Span(cifra(exp.pm25_inhalado_ug), className="estim-v"),
                  html.Span("µg de MP2,5", className="estim-u")], className="estim-cifra"),
        html.Div([html.Span(t, className="estim-chip") for t in chips], className="estim-chips"),
        html.P([html.Span(className=f"punto-cond {_c(aire['condicion'])}"),
                f" {interp.NOMBRES[aire['condicion']]} · {aire['fuente']}"], className="estim-fuente"),
        html.P("Para una fecha pasada se usa la medición más reciente, no el aire de ese día.",
               className="estim-aviso") if pasado else None,
    ])


VISTAS = (("salidas", "Salidas", "lista"), ("rutas", "Rutas", "ruta"), ("aire", "Tu aire", "pulmones"))
DURACIONES = (("todas", "Todas"), ("corta", "Hasta 2 h"), ("media", "2 a 4 h"), ("larga", "Más de 4 h"))


def vistas() -> html.Div:
    return html.Div([html.Button([icono(ico), html.Span(t)], id={"type": "bit-vista-btn", "v": k}, n_clicks=0,
                                 type="button", className="seg on" if k == "salidas" else "seg",
                                 **{"aria-keyshortcuts": str(i)})
                     for i, (k, t, ico) in enumerate(VISTAS, start=1)],
                    className="seg-group bit-vistas", role="tablist")


def cal_resumen(regs: list[dict], año: int, mes: int) -> str:
    n = len(bitacora.datos_calendario(regs, año, mes))
    return _plural(n, "día con salidas", "días con salidas") if n else "sin salidas"


def en_duracion(minutos: float, k: str) -> bool:
    return k == "todas" or (k == "corta" and minutos <= 120) or (k == "media" and 120 < minutos <= 240) or (
        k == "larga" and minutos > 240)


def _tramo(s: dict) -> str:
    return f"{cifra(s['km'])} km" + ("" if s["circuito"] else " ida y vuelta")


def _bbox(s: dict) -> str:
    lat = [p[0] for linea in s["lineas"] for p in linea]
    lon = [p[1] for linea in s["lineas"] for p in linea]
    return f"{min(lon):.5f},{min(lat):.5f},{max(lon):.5f},{max(lat):.5f}"


def aire_ruta(s: dict) -> str:
    a, e = s["aire"], s["exp"]
    if e is None:
        return "Sin mediciones de aire cerca"
    return f"{interp.NOMBRES.get(a['condicion'], a['condicion'])} · {cifra(e.pm25_efectivo)} µg/m³ en la ruta"


def _fila_ruta(s: dict, sel: str | None) -> html.Button:
    e, a = s["exp"], s["aire"]
    valor = (html.Span([html.Span(cifra(e.pm25_efectivo)), html.Small("µg/m³")],
                       className=f"salida-dosis {_c(a['condicion'])}",
                       title=f"MP2,5 estimado en la ruta ahora · {interp.NOMBRES.get(a['condicion'], '').lower()}")
             if e else html.Span("sin dato", className="salida-dosis"))
    donde = " · ".join(filter(None, [s["operador"], s["comuna"]]))
    datos = " · ".join([_tramo(s), f"↑ {cifra(s['sube_total_m'], 0)} m", duracion(s["minutos"])])
    return html.Button([
        icono(ICONO_ACTIVIDAD.get(s["actividad"], "montana"), "salida-ico"),
        html.Span([html.Span(s["nombre"], className="salida-lugar"),
                   html.Span(donde, className="salida-datos") if donde else None,
                   html.Span(datos, className="salida-datos")], className="salida-txt"),
        valor,
    ], className="ruta" + (" sel" if s["id"] == sel else ""), type="button",
        title=f"{s['nombre']}: ver en el mapa", **{"data-bit": "ruta", "data-ruta": s["id"], "data-bbox": _bbox(s)})


def rutas_lista(sugeridas: list[dict], sel: str | None, dur: str) -> list:
    filas = [s for s in sugeridas if en_duracion(s["minutos"], dur)]
    if not sugeridas:
        return [html.P("No hay rutas cargadas. Se generan con `python -m scripts.rutas`.", className="bit-vacio")]
    if not filas:
        return [html.P("Ninguna ruta dura eso.", className="bit-vacio")]
    out = [html.Div([_fila_ruta(s, sel) for s in filas], className="salidas rutas")]
    condiciones = [s["aire"]["condicion"] for s in sugeridas if s["aire"]]
    mejor = min(condiciones, key=CONDICIONES.index, default=None)
    if mejor and CONDICIONES.index(mejor) >= CONDICIONES.index("Alerta"):
        out.insert(0, html.Div(f"Ahora ninguna ruta tiene aire mejor que «{interp.NOMBRES[mejor].lower()}». "
                               f"{interp.DEPORTE[mejor][1]}", className="bl-notice is-warn", role="status"))
    return out


def ficha_ruta(s: dict) -> list:
    e, a = s["exp"], s["aire"]
    lat, lon = s["inicio"]
    campos = {"data-lugar": lugares.codificar({"nombre": s["nombre"], "lat": lat, "lon": lon}),
              "data-actividad": s["actividad"], "data-duracion": str(s["minutos"]), "data-distancia": str(s["km"]),
              "data-altitud": str(s["cota_max"])}
    donde = " · ".join(filter(None, [s["operador"], s["comuna"]]))
    estimacion = []
    if e:
        estimacion = [
            html.P([html.Span(className=f"punto-cond {_c(a['condicion'])}"),
                    f" {aire_ruta(s)}"], className="ruta-aire"),
            html.P(f"Respirarías unos {cifra(e.pm25_inhalado_ug, 0)} µg de MP2,5 "
                   f"({s['actividad'].lower()} de {duracion(s['minutos'])}). "
                   + (f"A {cifra(s['cota_max'], 0)} m se estima un {e.pureza_relativa_pct} % menos que en el valle."
                      if e.pureza_relativa_pct else "La ruta no sube de 650 m: la altura no descuenta nada.")),
            html.P(a["fuente"], className="salida-fuente"),
        ]
    else:
        estimacion = [html.P("No hay mediciones de aire cerca del inicio: no se puede estimar.")]
    return [
        html.Div([
            html.Div([icono("ruta", "ficha-ico"), html.Div([
                html.H3(s["nombre"], className="ficha-titulo"),
                html.P(donde or "Ruta de senderismo", className="ficha-sub"),
            ])], className="ficha-nombre"),
            boton("cerrar", "Cerrar (Esc)", **{"data-bit": "sin-ruta"}),
        ], className="ficha-cab"),
        html.Div([html.Span(_tramo(s)), html.Span(f"↑ {cifra(s['sube_total_m'], 0)} m"),
                  html.Span(f"~{duracion(s['minutos'])}"),
                  html.Span(f"{cifra(s['cota_min'], 0)}–{cifra(s['cota_max'], 0)} m")], className="ficha-cifras"),
        html.Div(estimacion, className="ruta-estim"),
        html.Div([
            html.Button([icono("mas"), "Registrar esta salida"], className="chip-accion is-principal", type="button",
                        title="Abre el formulario con la ruta, la duración, la distancia y la altura",
                        **{"data-bit": "registrar"}, **campos),
            html.Button([icono("centrar"), "Acercar"], className="chip-accion", type="button",
                        **{"data-bit": "encuadrar-ruta", "data-bbox": _bbox(s)}),
            html.A([icono("externo"), "OpenStreetMap"], href=s["osm"], target="_blank", rel="noopener",
                   className="chip-accion"),
        ], className="ficha-acciones"),
        html.P("Duración con la regla de Naismith. El aire es el de ahora, no el del día en que vayas.",
               className="bl-note"),
    ]


def _pct(v: float, total: float) -> float:
    return v / total * 100 if total else 0.0


def _medidor(nombre: str, valor: str, pct: float, ico=None, titulo: str | None = None) -> html.Div:
    return html.Div([
        html.Div([ico, html.Span(nombre, className="med-n"), html.Span(valor, className="med-v")], className="med-cab"),
        html.Div(html.Span(style={"width": f"{min(pct, 100):.1f}%"}), className="med-barra"),
    ], className="med", title=titulo)


def _seccion(titulo: str, *hijos, extra: str | None = None) -> html.Section:
    return html.Section([html.Div([html.H4(titulo), html.Span(extra, className="sec-n") if extra else None],
                                  className="aire-tit"), *hijos], className="bit-bloque aire-sec")


def _condiciones(res: dict) -> html.Section:
    total = res["n"]
    limpio = dict(res["condiciones"]).get("Bueno", 0)
    filas = res["condiciones"] + ([("sin dato", res["sin_condicion"])] if res["sin_condicion"] else [])
    segmentos = [html.Span(className=f"seg-c {_c(c) if c != 'sin dato' else ''}", style={"flexGrow": n},
                           title=f"{interp.NOMBRES.get(c, 'Sin dato')}: {_plural(n, 'salida', 'salidas')}")
                 for c, n in filas]
    leyenda = [html.Li([html.I(className=f"punto-cond {_c(c) if c != 'sin dato' else ''}"),
                        interp.NOMBRES.get(c, "Sin dato"), html.B(str(n)), html.Span(f"{_pct(n, total):.0f} %")])
               for c, n in filas]
    return _seccion("Con qué aire saliste", html.Div(segmentos, className="barra-seg"),
                    html.Ul(leyenda, className="ley-lista ley-cond"),
                    extra=f"{limpio} de {total} con aire limpio")


def _actividades(res: dict) -> html.Section:
    total = sum(m for _, m in res["minutos"])
    return _seccion("Tiempo por actividad", html.Div([
        _medidor(a, duracion(m), _pct(m, total), ico=icono(ICONO_ACTIVIDAD.get(a, "caminar")),
                 titulo=f"{a}: {_pct(m, total):.0f} % de tu tiempo en movimiento") for a, m in res["minutos"]],
        className="meds"), extra=duracion(total))


def _guia(res: dict) -> html.Section | None:
    c = res["pm25"]
    if c is None:
        return None
    escala = max(2 * GUIA_PM25, c * 1.25)
    fuera = res["n"] - res["con_pm25"]
    nota = ("Promedio de la medición horaria de MP2,5 en la estación más cercana al registrar cada salida, ponderado "
            "por su duración. La guía de la OMS (2021) se refiere al promedio de 24 h, así que la comparación es "
            "aproximada.")
    if fuera:
        nota += (" Una salida no tiene la medición guardada y no entra en el promedio." if fuera == 1 else
                 f" {fuera} salidas no tienen la medición guardada y no entran en el promedio.")
    return _seccion(
        "Frente a la guía de la OMS",
        html.Div([html.Span(className="guia-v", style={"width": f"{c / escala * 100:.1f}%"}),
                  html.I(className="guia-ref", style={"left": f"{GUIA_PM25 / escala * 100:.1f}%"},
                         title=f"Guía OMS: {GUIA_PM25:.0f} µg/m³ en 24 h")], className="guia"),
        html.Div([html.Span(f"Tus salidas: {cifra(c)} µg/m³"), html.Span(f"Guía OMS: {GUIA_PM25:.0f}")],
                 className="guia-ejes"),
        html.P(nota, className="aire-nota"),
        extra="por debajo" if c <= GUIA_PM25 else "por encima")


def _meses(res: dict, año: int, mes: int) -> html.Section:
    titulo = "MP2,5 de tus salidas, últimos 6 meses"
    valores = [m["pm25"] for m in res["meses"] if m["pm25"] is not None]
    if not valores:
        return _seccion(titulo, html.P("Ninguna salida de estos meses tiene guardada la medición de MP2,5.",
                                       className="aire-nota"))
    escala = max(*valores, GUIA_PM25) * 1.15
    cifras, pistas, nombres = [], [], []
    for m in res["meses"]:
        v, on = m["pm25"], " on" if (m["año"], m["mes"]) == (año, mes) else ""
        nombre = f"{MESES[m['mes'] - 1]} {m['año']}".capitalize()
        detalle = f"{nombre}: {cifra(v)} µg/m³" if v is not None else f"{nombre}: sin mediciones guardadas"
        cifras.append(html.Span("–" if v is None else cifra(v, 0), className="mes-v" + on, title=detalle))
        barra = html.Span(style={"height": f"{v / escala * 100:.1f}%"}) if v is not None else None
        pistas.append(html.Div(barra, className="mes-pista" + on, title=detalle))
        nombres.append(html.Span(MESES_CORTOS[m["mes"] - 1], className="mes-k" + on))
    guia = html.I(className="meses-guia", style={"bottom": f"{GUIA_PM25 / escala * 100:.1f}%"})
    return _seccion(
        titulo,
        html.Div([html.Div(cifras, className="meses-fila"),
                  html.Div([*pistas, guia], className="meses-fila meses-area"),
                  html.Div(nombres, className="meses-fila")], className="meses"),
        html.P([html.I(className="ley-guia"), f"Guía OMS: {GUIA_PM25:.0f} µg/m³ en 24 h"], className="meses-ley"),
        extra="µg/m³")


def tu_aire(res: dict, año: int, mes: int) -> list:
    nombre = MESES[mes - 1]
    if not res["n"]:
        bloques = [html.P(f"No registraste salidas en {nombre}. Cambia de mes con las flechas o registra una salida.",
                          className="bit-vacio")]
    else:
        bloques = [_condiciones(res), _guia(res), _actividades(res)]
    bloques.append(_meses(res, año, mes))
    bloques.append(html.Details([
        html.Summary("Cómo se calcula", className="sec-cab"),
        html.P("Cada salida guarda la medición horaria de MP2,5 de la estación SINCA más cercana al lugar en el momento "
               "de registrarla, y la condición que resulta de aplicarle los tramos GEC. En una salida con fecha pasada, "
               "esa medición es la del momento del registro.", className="sec-cuerpo aire-nota"),
    ], className="sec"))
    return bloques

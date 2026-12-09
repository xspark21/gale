"""Aire: mapa de la condición GEC por estación (real) o por comuna (simulado, con IDW) y estadísticos de la seleccionada."""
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
    no_update,
)

from src.boletin.gec import ACCIONES, condiciones_24h
from src.boletin.gec import color as gec_color
from src.datos.series import (
    ALERT_AQI,
    DEFAULT_REGION,
    ENT,
    ENTS,
    REAL,
    current_data,
    default_station_for,
    latest_rows,
)
from src.dominio import interpretacion as interp
from src.ui.choropleth import choropleth_figure, legend
from src.ui.components import (
    aire_series,
    aire_stats,
    dn,
    dual,
    fill,
    heatmap,
    num,
    panel,
    st_link,
    station_table,
)
from src.ui.mascota import comp_mascota_reactiva
from src.ui.modo import hechos, normalizar

dash.register_page(__name__, path="/aire", name="Aire", title="Red de monitoreo · Aire", order=3)

EMPTY = html.P("Sin datos para esta región.", className="empty")

ICA_HELP = ("Riesgo respiratorio ahora mismo, según la escala EPA calculada con PM2.5. "
            "0–50: aire limpio, sin precaución. 51–100: aceptable, pero asmáticos y niños pueden notar síntomas. "
            "101–150: alerta para grupos sensibles, reduce esfuerzo al aire libre. "
            "151–200: toda la población debería reducir actividad al aire libre. "
            "Sobre 200: evita salir si puedes.")

MODEL_HELP = (
    "Cada punto es una estación de monitoreo SINCA (Ministerio del Medio Ambiente), coloreada con su condición GEC "
    "(promedio de 24 h de MP2,5 y MP10; si la estación mide solo uno, se usa ese). Los datos son preliminares, sin validar. "
    "Solo se muestran estaciones con PM2,5 en las últimas 24 h; no se estima nada para comunas sin estación."
) if REAL else ("Cada comuna se colorea con su condición GEC (promedio de 24 h de MP2,5 y MP10). Las comunas con estación "
              "usan su serie simulada del CSV; las demás se estiman por IDW desde las estaciones de la región, corrigiendo "
              "por viento (dispersa) y lluvia (lava la atmósfera). La columna 'Fuente' de la tabla indica de cuál de los "
              "dos casos viene cada dato.")

layout = html.Div(
    id="air-root",
    className="bl us-page",
    **{"data-theme": "light"},
    children=[
        dcc.Store(id="aire-view", data="tabla"),
        html.Header([
            html.Div([
                html.P(id="air-kicker", children="Plan GEC 2026 · Monitoreo regional", className="bl-kicker"),
                html.H1("Calidad del aire / GEC", className="bl-brand"),
            ]),
            html.Div(
                id="air-mascot-wrap",
                children=comp_mascota_reactiva(
                    condicion="Bueno",
                    frase_personalizada="Selecciona una estación para evaluar si conviene entrenar o usar N95.",
                ),
            ),
        ], className="bl-top"),
        html.Div(className="view split", children=[
            html.Div(className="col", children=[
                panel(
                    f"Mapa de {ENTS.lower()}",
                    [fill("aire-map"), legend()],
                    sub=f"Color: condición GEC (promedio 24 h). Punto: {ENT.lower()}",
                    help_text=MODEL_HELP,
                    cls="grow",
                ),
                panel(
                    f"{ENTS} de la red",
                    html.Div(id="aire-network", className="net-body"),
                    sub="Ordenada por condición GEC y MP2,5 (24 h)",
                    actions=[
                        html.Button("Tabla", id="view-tabla", className="seg on", n_clicks=0, type="button"),
                        html.Button("Evolución 48 h", id="view-calor", className="seg", n_clicks=0, type="button"),
                    ],
                ),
            ]),
            html.Div(className="col col-detail", children=[
                html.Div(id="aire-head", className="station-head us-section"),
                panel(
                    "Resumen de 24 h",
                    [
                        html.Div(id="aire-stats", className="compact-stats-wrap"),
                        html.Details(
                            [
                                html.Summary("Cómo se calcula"),
                                html.P(id="aire-notes", className="notes bl-note"),
                            ],
                            className="more us-disclosure",
                            style={"marginTop": "10px"},
                        ),
                    ],
                ),
                panel(
                    "Últimas 48 h",
                    fill("aire-series"),
                    sub="Líneas punteadas: niveles de referencia",
                    cls="grow",
                ),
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
    Output("air-root", "data-theme", allow_duplicate=True),
    Input("theme", "data"),
    prevent_initial_call="initial_duplicate",
)


@callback(
    Output("air-kicker", "children"),
    Input("meta-stamp", "data"),
)
def _actualizar_kicker_aire(stamp):
    return f"Plan GEC 2026 · {stamp}" if stamp else "Plan GEC 2026 · Monitoreo regional"


@callback(
    Output("aire-view", "data"),
    Output("view-tabla", "className"),
    Output("view-calor", "className"),
    Input("view-tabla", "n_clicks"),
    Input("view-calor", "n_clicks"),
)
def switch_view(*_):
    view = "calor" if ctx.triggered_id == "view-calor" else "tabla"
    return view, "seg on" if view == "tabla" else "seg", "seg on" if view == "calor" else "seg"


@callback(
    Output("aire-head", "children"),
    Output("aire-stats", "children"),
    Output("aire-notes", "children"),
    Output("aire-map", "figure"),
    Output("aire-series", "figure"),
    Output("aire-network", "children"),
    Output("air-mascot-wrap", "children"),
    Input("data-key", "data"),
    Input("station", "data"),
    Input("region-select", "value"),
    Input("map-focus", "data"),
    Input("theme", "data"),
    Input("aire-view", "data"),
    Input("modo", "data"),
)
def update_aire(_, station, region, focus, theme, view, modo):
    usual = normalizar(modo) == "usual"
    region = region or DEFAULT_REGION
    df = current_data(region)
    if df is None or df.empty:
        mascot_vacio = comp_mascota_reactiva(
            condicion="Regular",
            frase_personalizada="Sin mediciones de aire en esta región.",
        )
        return [EMPTY], "", "", {}, {}, "", mascot_vacio

    station = station or default_station_for(region)
    series = df[df["estacion"] == station]
    if series.empty:
        station = default_station_for(region)
        series = df[df["estacion"] == station]

    latest = latest_rows(df)
    gec = condiciones_24h(df)
    row = series.iloc[-1]
    measured = bool(row["has_station"])
    g = gec.loc[station] if station in gec.index else None
    cond = g["cond"] if g is not None else "Sin dato"
    color = gec_color(cond)
    frase = (
        (interp.consejo(cond)[0] if usual else ACCIONES[cond]["general"][0])
        if g is not None
        else "Sin mediciones suficientes en las últimas 24 h."
    )

    cond_mascota = cond if cond in ("Bueno", "Regular", "Alerta", "Preemergencia", "Emergencia") else "Regular"
    if g is not None and usual:
        frase_mascota = f"{station}: {interp.NOMBRES[cond].lower()} ({interp.cig_corto(g['pm25'])})."
    elif g is not None:
        frase_mascota = f"{station}: {cond} · MP2,5 24 h {g['pm25']:.0f} µg/m³."
    else:
        frase_mascota = f"{station}: datos insuficientes en 24 h."

    mascot = comp_mascota_reactiva(
        condicion=cond_mascota,
        frase_personalizada=frase_mascota,
    )

    if usual and g is not None:
        valor = html.Span(interp.NOMBRES[cond], className="aqi-value is-text")
        unidad = []
    else:
        valor = html.Span(f"{g['pm25']:.0f}" if g is not None else "–", className="aqi-value")
        unidad = [
            html.Span("µg/m³ MP2,5 · 24 h", className="aqi-unit"),
            # el ICA (EPA) sigue visible como número de referencia, con su ayuda contextual (Shift)
            html.Span(f"ICA {int(row['aqi'])}", className="aqi-unit", **{"data-help": ICA_HELP}),
        ]

    origen = "" if measured else f" Valor modelado por IDW desde {row['nearest_station']} ({row['nearest_km']:.1f} km)."
    head = [
        html.Div(
            [
                html.Div([st_link("clima", station, "Ver en Clima"), " · ", region], className="station-crumb"),
                html.P(f"Estación {station}", className="bl-kicker"),
                html.H2(frase, className="us-section-title", style={"fontSize": "1.22rem", "lineHeight": "1.3"}),
                html.P(origen.strip(), className="us-section-meta") if origen else None,
            ],
            style={"--cond": color, "flex": "1", "minWidth": "220px"},
            **{"data-tip": f"st:aire:{station}"},
        ),
        html.Div(
            [valor, *unidad, html.Span([html.Span(className="aqi-dot"), cond], className="aqi-label")],
            className="aqi-block",
            style={"--cond": color},
        ),
    ]

    src = "medición SINCA preliminar" if REAL else "serie de la estación (simulada)" if measured else f"modelado por IDW desde {row['nearest_station']}"
    if usual:
        stats = (
            hechos(interp.resumen_estacion(cond, g["pm25"]))
            if g is not None
            else html.P("Sin datos suficientes.", className="empty")
        )
        notes = (
            "El nivel se calcula con el promedio de 24 h de MP2,5 y MP10 (manda el peor de los dos). "
            + interp.NOTA_EQUIVALENCIA
            + f" Dato {src}."
        )
    else:
        stats = aire_stats(series, ALERT_AQI)
        ratio = row["pm25"] / row["pm10"] if row["pm10"] == row["pm10"] and row["pm10"] else float("nan")
        notes = dual(
            f"Ventana de 24 h. Dato {src}. Condición Plan GEC 2026: promedio 24 h de MP2,5 y MP10.",
            f"Condición Plan GEC 2026: promedio 24 h de MP2,5 y MP10. ICA (escala EPA sobre PM2,5) de referencia: "
            f"alerta técnica sobre {ALERT_AQI}. Mín., máx., media, mediana y P95 de 24 h; horas sobre guía OMS 2021. "
            f"Relación MP2,5/MP10 actual: {num(ratio, 2)}. Dato {src}. Fuentes: EPA y OMS.",
        )

    if view == "calor":
        network = fill(figure=heatmap(df, theme))
    else:
        tab = latest.merge(
            gec[["pm10", "pm25", "nivel", "cond"]].rename(columns={"pm10": "pm10_24", "pm25": "pm25_24"}),
            left_on="estacion",
            right_index=True,
            how="inner",
        ).sort_values(["nivel", "pm25_24"], ascending=False)
        if usual:
            records = [
                (r["estacion"], [r["estacion"], interp.NOMBRES[r["cond"]], interp.cig_corto(r["pm25_24"])])
                for _, r in tab.iterrows()
            ]
            foot = [["Promedio", interp.NOMBRES[gec_cond_media(tab)], interp.cig_corto(tab["pm25_24"].mean())]]
            network = station_table([ENT, "Aire hoy", "Equivale a"], records, station, foot, "aire",
                                    tip_mode=True, link_page="clima")
        else:
            gases = tab["o3"].notna().any() or tab["no2"].notna().any()   # en modo real aún no se publican
            records = [
                (
                    r["estacion"],
                    [
                        r["estacion"],
                        r["cond"],
                        num(r["pm25_24"], 0),
                        num(r["pm10_24"], 0),
                        str(int(r["aqi"])),
                        *([num(r["o3"], 0), num(r["no2"])] if gases else []),
                        "SINCA" if REAL else "Estación" if r["has_station"] else f"Modelado ({r['nearest_km']:.0f} km)",
                        dn(r["pm25_24"]),
                        dn(r["aqi"]),
                    ],
                )
                for _, r in tab.iterrows()
            ]
            cols = ["pm25_24", "pm10_24", "aqi", "o3", "no2"]
            st_only = tab[tab["has_station"]]
            base = st_only if not st_only.empty else tab
            mean, std = base[cols].mean(), base[cols].std(ddof=1)
            sufijo = " (con estación)" if (not st_only.empty and not REAL) else ""
            g_mean = [num(mean["o3"], 0), num(mean["no2"])] if gases else []
            g_std = [num(std["o3"], 0), num(std["no2"])] if gases else []
            foot = [
                ["Media" + sufijo, "", num(mean["pm25_24"], 0), num(mean["pm10_24"], 0), num(mean["aqi"], 0),
                 *g_mean, "", "", ""],
                ["DE" + sufijo, "", num(std["pm25_24"], 0), num(std["pm10_24"], 0), num(std["aqi"], 0),
                 *g_std, "", "", ""],
            ]
            network = station_table(
                [ENT, "Condición", "MP2,5", "MP10", "ICA", *(["O₃", "NO₂"] if gases else []), "Fuente",
                 ("MP2,5 exacto", "tech"), ("ICA exacto", "tech")],
                records,
                station,
                foot,
                "aire",
                tip_mode=True,
                link_page="clima",
            )

    return (
        head,
        stats,
        notes,
        choropleth_figure(latest, theme, station, focus, region, gec),
        aire_series(df, station, theme),
        network,
        mascot,
    )


def gec_cond_media(tab):
    """Condición GEC del promedio de las estaciones listadas."""
    from src.boletin.gec import clasificar
    return clasificar(tab["pm10_24"].mean(), tab["pm25_24"].mean())[1]


@callback(
    Output("station", "data", allow_duplicate=True),
    Output("map-focus", "data", allow_duplicate=True),
    Input("aire-map", "clickData"),
    State("station", "data"),
    State("map-focus", "data"),
    prevent_initial_call=True,
)
def select_station_map(click, current_station, current_focus):
    if not click:
        return no_update, no_update
    picked = click["points"][0].get("customdata", no_update)
    if picked is no_update:
        return no_update, no_update
    if picked == current_station:
        seq = (current_focus or {}).get("seq", 0) + 1
        return picked, {"station": picked, "seq": seq}
    return picked, no_update


@callback(
    Output("station", "data", allow_duplicate=True),
    Output("map-focus", "data", allow_duplicate=True),
    Input({"type": "st-row", "page": "aire", "name": ALL}, "n_clicks"),
    State("station", "data"),
    State("map-focus", "data"),
    prevent_initial_call=True,
)
def select_station_table(_rows, current_station, current_focus):
    trig = ctx.triggered_id
    if not isinstance(trig, dict) or not ctx.triggered[0]["value"]:
        return no_update, no_update
    picked = trig["name"]
    if picked == current_station:
        seq = (current_focus or {}).get("seq", 0) + 1
        return picked, {"station": picked, "seq": seq}
    return picked, no_update

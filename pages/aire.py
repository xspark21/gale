"""Aire: mapa del ICA y estadísticos de contaminantes de la estación seleccionada."""
from __future__ import annotations

import dash
from dash import ALL, Input, Output, State, callback, clientside_callback, ctx, dcc, html, no_update

from src import interpretacion as interp
from src.choropleth import choropleth_figure, legend
from src.components import (
    aire_series,
    aire_stats,
    fill,
    heatmap,
    num,
    panel,
    station_table,
)
from src.data import (
    ALERT_AQI,
    DEFAULT_REGION,
    current_data,
    default_station_for,
    latest_rows,
)
from src.gec import ACCIONES, color as gec_color, condiciones_24h
from src.mascota import comp_mascota_reactiva
from src.modo import hechos, normalizar

dash.register_page(__name__, path="/aire", name="Aire", title="Red de monitoreo · Aire", order=3)

EMPTY = html.P("Sin datos para esta región.", className="empty")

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
                    "Mapa de estaciones",
                    [fill("aire-map"), legend()],
                    sub="Color: condición GEC (promedio 24 h). Punto: estación",
                    cls="grow",
                ),
                panel(
                    "Red de estaciones",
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
    Input("refresh", "n_intervals"),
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
        unidad = [html.Span("µg/m³ MP2,5 · 24 h", className="aqi-unit")]

    pm25_val = float(g["pm25"]) if g is not None else None
    head = [
    html.Div(
        [
            html.P(f"Estación {station}", className="bl-kicker"),
            html.H2(frase, className="us-section-title", style={"fontSize": "1.22rem", "lineHeight": "1.3"}),
        ],
        style={"--cond": color, "flex": "1", "minWidth": "220px"},
    ),
    html.Div(
        [valor, *unidad, html.Span([html.Span(className="aqi-dot"), cond], className="aqi-label")],
        className="aqi-block",
        style={"--cond": color},
    ),
]

    if usual:
        stats = (
            hechos(interp.resumen_estacion(cond, g["pm25"]))
            if g is not None
            else html.P("Sin datos suficientes.", className="empty")
        )
        notes = (
            "El nivel se calcula con el promedio de 24 h de MP2,5 y MP10 (manda el peor de los dos). "
            + interp.NOTA_EQUIVALENCIA
        )
    else:
        stats = aire_stats(series, ALERT_AQI)
        ratio = row["pm25"] / row["pm10"] if row["pm10"] else 0.0
        notes = (
            f"Condición Plan GEC 2026: promedio 24 h de MP2,5 y MP10. ICA (escala EPA sobre PM2,5) de referencia: "
            f"alerta técnica sobre {ALERT_AQI}. Mín., máx., media, mediana y P95 de 24 h; horas sobre guía OMS 2021. "
            f"Relación MP2,5/MP10 actual: {ratio:.2f}."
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
            network = station_table(["Estación", "Aire hoy", "Equivale a"], records, station, foot, "aire")
        else:
            records = [
                (
                    r["estacion"],
                    [
                        r["estacion"],
                        r["cond"],
                        num(r["pm25_24"], 0),
                        num(r["pm10_24"], 0),
                        str(int(r["aqi"])),
                        num(r["o3"], 0),
                        num(r["no2"]),
                    ],
                )
                for _, r in tab.iterrows()
            ]
            cols = ["pm25_24", "pm10_24", "aqi", "o3", "no2"]
            mean, std = tab[cols].mean(), tab[cols].std(ddof=1)
            foot = [
                [
                    "Media",
                    "",
                    num(mean["pm25_24"], 0),
                    num(mean["pm10_24"], 0),
                    num(mean["aqi"], 0),
                    num(mean["o3"], 0),
                    num(mean["no2"]),
                ],
                [
                    "DE",
                    "",
                    num(std["pm25_24"], 0),
                    num(std["pm10_24"], 0),
                    num(std["aqi"], 0),
                    num(std["o3"], 0),
                    num(std["no2"]),
                ],
            ]
            network = station_table(
                ["Estación", "Condición", "MP2,5", "MP10", "ICA", "O₃", "NO₂"],
                records,
                station,
                foot,
                "aire",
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
    from src.gec import clasificar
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
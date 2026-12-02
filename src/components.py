"""Componentes reutilizables: tablas, bloques de texto y figuras de Plotly (tema claro y oscuro)."""
from __future__ import annotations

import json
import uuid
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from dash import ctx, dcc, html, no_update
from plotly.subplots import make_subplots

from src.aqi import POLLUTANTS, aqi_category
from src.stats import summarize

# Debe coincidir con las variables de assets/css/base.css
THEMES = {
    "light": {"bg": "#ffffff", "fg": "#1d1f21", "muted": "#6b7076", "line": "#e1e3e6",
              "accent": "#35557a", "map": "carto-positron"},
    "dark": {"bg": "#1a1c1f", "fg": "#e3e5e8", "muted": "#8b9097", "line": "#2a2d31",
             "accent": "#8fa9c9", "map": "carto-darkmatter"},
}
FONT = "Source Sans 3, system-ui, sans-serif"
GRAPH_CONFIG = {"displayModeBar": False, "responsive": True}
_GEOJSON_PATH = Path("data/comunas_chile.geojson")
_COMUNAS_GEO = json.loads(_GEOJSON_PATH.read_text(encoding="utf-8")) if _GEOJSON_PATH.exists() else None


def theme_of(value: str | None) -> dict:
    return THEMES.get(value or "light", THEMES["light"])


# ---------------------------------------------------------------------------
# Formato
# ---------------------------------------------------------------------------
def num(v: float, d: int = 1) -> str:
    return f"{v:.{d}f}".replace("-", "\u2212")


def signed(v: float, d: int = 1) -> str:
    if round(v, d) == 0:
        return num(0, d)
    return f"{v:+.{d}f}".replace("-", "\u2212")


# ---------------------------------------------------------------------------
# Estructura
# ---------------------------------------------------------------------------
# En src/components.py: modifica la función panel() para incluir el botón de expandir ⤢
def panel(title, children, sub: str | None = None, actions=None, cls: str = "") -> html.Section:
    uid = str(uuid.uuid4())[:8]
    head = [html.H2(title, className="panel-title")]
    if sub:
        head.append(html.P(sub, className="panel-sub"))

    expand_btn = html.Button("⤢", id={"type": "expand-btn", "id": uid}, className="expand-btn",
                             title="Expandir panel", n_clicks=0, type="button")
    act_children = []
    if actions is not None:
        act_children.extend(actions if isinstance(actions, list) else [actions])
    act_children.append(expand_btn)

    header = html.Div(
        [html.Div(head, className="panel-heading"), html.Div(act_children, className="panel-actions")],
        className="panel-head",
    )
    return html.Section(
        [header, html.Div(children, className="panel-body")],
        id={"type": "panel-box", "id": uid},
        className=f"panel {cls}".strip(),
    )

def fill(graph_id: str | None = None, figure: go.Figure | None = None) -> html.Div:
    """Gráfico que ocupa todo el alto disponible del contenedor."""
    kwargs = {"id": graph_id} if graph_id else {}
    if figure is not None:
        kwargs["figure"] = figure
    return html.Div(
        dcc.Graph(config=GRAPH_CONFIG, className="graph",
                  style={"position": "absolute", "inset": 0, "height": "100%", "width": "100%"}, **kwargs),
        className="fill",
    )


def metric(label: str, value: str, foot: str | None = None) -> html.Div:
    return html.Div([html.Span(label, className="metric-label"),
                     html.Span(value, className="metric-value"),
                     html.Span(foot, className="metric-foot") if foot else None], className="metric")


def pairs(items: list[tuple[str, str]]) -> html.Dl:
    out = []
    for k, v in items:
        out += [html.Dt(k), html.Dd(v)]
    return html.Dl(out, className="pairs")


def table(header: list[str], rows: list[list], foot: list[list] | None = None, cls: str = "") -> html.Div:
    """Tabla de datos. La primera columna es texto y el resto numérico."""
    def cell(tag, i, c):
        return tag(c, className="" if i == 0 else "num")
    head = html.Thead(html.Tr([cell(html.Th, i, h) for i, h in enumerate(header)]))
    body = html.Tbody([html.Tr([cell(html.Td, i, c) for i, c in enumerate(r)]) for r in rows])
    parts = [head, body]
    if foot:
        parts.append(html.Tfoot([html.Tr([cell(html.Td, i, c) for i, c in enumerate(r)]) for r in foot]))
    return html.Div(html.Table(parts, className=f"data {cls}".strip()), className="table-wrap")


def station_table(header: list[str], records: list[tuple[str, list]], selected: str | None,
                  foot: list[list] | None = None, page: str = "") -> html.Div:
    """Tabla de estaciones; cada fila es clicable y selecciona la estación."""
    head = html.Thead(html.Tr([html.Th(h, className="" if i == 0 else "num") for i, h in enumerate(header)]))
    rows = [html.Tr([html.Td(c, className="" if i == 0 else "num") for i, c in enumerate(cells)],
                    id={"type": "st-row", "page": page, "name": name}, n_clicks=0,
                    className="pick selected" if name == selected else "pick")
            for name, cells in records]
    parts = [head, html.Tbody(rows)]
    if foot:
        parts.append(html.Tfoot([html.Tr([html.Td(c, className="" if i == 0 else "num") for i, c in enumerate(r)])
                                 for r in foot]))
    return html.Div(html.Table(parts, className="data"), className="table-wrap")


def label_unit(name: str, unit: str) -> list:
    return [name, html.Span(f" {unit}", className="unit")]


# ---------------------------------------------------------------------------
# Tablas de estadísticos
# ---------------------------------------------------------------------------
def clima_stats(series: pd.DataFrame, rows_spec) -> html.Div:
    header = ["Variable", "Actual", "Δ 1 h", "Mín.", "Máx.", "Media", "Mediana", "Desv. est.", "Tend. 6 h"]
    rows = []
    for key, name, unit, d in rows_spec:
        s = summarize(series[key])
        rows.append([label_unit(name, unit), num(s["actual"], d), signed(s["delta"], d), num(s["min"], d),
                     num(s["max"], d), num(s["mean"], d), num(s["median"], d), num(s["std"], d + 1),
                     signed(s["slope"], d + 1)])
    return table(header, rows)


def aire_stats(series: pd.DataFrame, alert_aqi: int) -> html.Div:
    header = ["Indicador", "Actual", "Guía OMS", "% de la guía", "Mín.", "Máx.", "Media", "Mediana", "P95",
              "Horas sobre guía"]
    s = summarize(series["aqi"])
    over = int((series["aqi"].iloc[-24:] > alert_aqi).sum())
    rows = [[label_unit("ICA", ""), num(s["actual"], 0), "\u2014", "\u2014", num(s["min"], 0), num(s["max"], 0),
             num(s["mean"], 0), num(s["median"], 0), num(s["p95"], 0), str(over)]]
    for key, (name, guide, unit, d) in POLLUTANTS.items():
        s = summarize(series[key])
        pct = s["actual"] / guide * 100
        over = int((series[key].iloc[-24:] > guide).sum())
        rows.append([
            label_unit(name, unit), num(s["actual"], d), num(guide, 0 if guide >= 10 else 1),
            html.Span(f"{pct:.0f} %", className="over" if pct > 100 else ""),
            num(s["min"], d), num(s["max"], d), num(s["mean"], d), num(s["median"], d), num(s["p95"], d), str(over),
        ])
    return table(header, rows)


# ---------------------------------------------------------------------------
# Figuras
# ---------------------------------------------------------------------------
def _base(fig: go.Figure, T: dict, margin: dict) -> go.Figure:
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", autosize=True, showlegend=False,
        font={"family": FONT, "color": T["fg"], "size": 11}, margin=margin,
        hoverlabel={"bgcolor": T["bg"], "bordercolor": T["line"], "font": {"family": FONT, "color": T["fg"], "size": 12}},
        uirevision="keep",
    )
    return fig


def _axes(fig: go.Figure, T: dict) -> None:
    fig.update_xaxes(gridcolor=T["line"], zeroline=False, linecolor=T["line"], tickfont={"size": 10, "color": T["muted"]})
    fig.update_yaxes(gridcolor=T["line"], zeroline=False, showline=False, nticks=3,
                     tickfont={"size": 10, "color": T["muted"]})

def _heat_color(aqi: float) -> str:
    if aqi <= 50:
        return "rgba(46, 204, 113, 0.16)"   # Bueno (verde)
    if aqi <= 100:
        return "rgba(241, 196, 15, 0.22)"   # Moderado (amarillo)
    if aqi <= 150:
        return "rgba(230, 126, 34, 0.26)"   # Dañino grupos sensibles (naranja)
    return "rgba(231, 76, 60, 0.28)"        # Dañino / Alerta (rojo más traslúcido)

import numpy as np


def _thermal_grid(latest: pd.DataFrame, n: int = 22) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Interpola un campo continuo de temperatura (IDW) sobre la extensión de la región."""
    lats = latest["lat"].to_numpy(dtype=float)
    lons = latest["lon"].to_numpy(dtype=float)
    temps = latest["temp"].to_numpy(dtype=float)

    # Margen de 0.8° alrededor de la región para cubrir costa y alrededores sin bordes cortados
    pad = 0.8
    grid_lat = np.linspace(lats.min() - pad, lats.max() + pad, n)
    grid_lon = np.linspace(lons.min() - pad, lons.max() + pad, n)
    glon, glat = np.meshgrid(grid_lon, grid_lat)

    # Interpolación inversa de la distancia (IDW) vectorizada
    d2 = (glat[..., None] - lats) ** 2 + (glon[..., None] - lons) ** 2 + 1e-4
    w = 1.0 / d2
    z = np.sum(w * temps, axis=-1) / np.sum(w, axis=-1)
    return glat.ravel(), glon.ravel(), z.ravel()


def map_figure(latest: pd.DataFrame, theme: str, selected: str | None, mode: str,
               focus: dict | None = None, relayout: dict | None = None) -> go.Figure:
    T = theme_of(theme)
    fig = go.Figure()

    if mode == "aire":
        values = [f"{int(a)}" for a in latest["aqi"]]
        # Hover completo con calidad del aire + variables meteorológicas
        hover = [
            f"<b>{e}</b><br>"
            f"ICA: <b>{int(a)}</b> ({aqi_category(a)['label']})<br>"
            f"PM2.5: {p25:.1f} µg/m³ · PM10: {p10:.1f} µg/m³<br>"
            f"O₃: {o3:.0f} µg/m³ · NO₂: {no2:.1f} µg/m³<br>"
            f"Temp: {t:.1f} °C · Hum: {h:.0f}% · Viento: {w:.0f} km/h"
            for e, a, p25, p10, o3, no2, t, h, w in zip(
                latest["estacion"], latest["aqi"], latest["pm25"], latest["pm10"],
                latest["o3"], latest["no2"], latest["temp"], latest["humedad"], latest["viento"]
            )
        ]
        # Zonas de calor ligeras (halos radiales por estación según ICA, 0 lag en WebGL)
        fig.add_trace(go.Scattermap(
            lat=latest["lat"],
            lon=latest["lon"],
            mode="markers",
            marker={
                "size": [min(95, max(42, a * 0.65)) for a in latest["aqi"]],
                "color": [_heat_color(a) for a in latest["aqi"]],
                "opacity": 1,
            },
            hoverinfo="skip",
        ))
    else:
        values = [f"{t:.1f}°" for t in latest["temp"]]
        hover = [
            f"<b>{e}</b><br>"
            f"Temp: <b>{t:.1f} °C</b> · Humedad: {h:.0f}%<br>"
            f"Viento: {w:.0f} km/h · Presión: {pr:.1f} hPa<br>"
            f"ICA: {int(a)} ({aqi_category(a)['label']})"
            for e, t, h, w, pr, a in zip(
                latest["estacion"], latest["temp"], latest["humedad"],
                latest["viento"], latest["presion"], latest["aqi"]
            )
        ]
        if _COMUNAS_GEO is not None:
            fig.add_trace(go.Choroplethmap(
                geojson=_COMUNAS_GEO,
                locations=latest["estacion"],
                featureidkey="properties.Comuna",
                z=latest["temp"],
                zmin=0,
                zmax=35,
                colorscale=[
                    [0.00, "#102a83"],  # <= 0 °C: Azul muy oscuro (helado)
                    [0.25, "#1f6feb"],  # ~ 9 °C: Azul frío
                    [0.45, "#38bdf8"],  # ~ 16 °C: Celeste templado
                    [0.65, "#34d399"],  # ~ 23 °C: Verde agua cálido suave
                    [0.82, "#f59e0b"],  # ~ 29 °C: Naranja calor
                    [1.00, "#dc2626"],  # >= 35 °C: Rojo calor extremo
                ],
                marker={"opacity": 0.42, "line": {"width": 0.6, "color": T["line"]}},
                showscale=False,
                hoverinfo="skip",
            ))

    is_sel = [e == selected for e in latest["estacion"]]
    labels = [f"{e}  {v}" if s else v for e, v, s in zip(latest["estacion"], values, is_sel)]

    fig.add_trace(go.Scattermap(
        lat=latest["lat"], lon=latest["lon"], mode="markers+text", customdata=latest["estacion"],
        marker={"size": [20 if s else 16 for s in is_sel], "color": T["accent"], "opacity": 1},
        text=labels, textposition="top center", textfont={"family": FONT, "size": 12, "color": T["fg"]},
        hovertext=hover, hoverinfo="text",
    ))
    rest = latest[[not s for s in is_sel]]
    fig.add_trace(go.Scattermap(
        lat=rest["lat"], lon=rest["lon"], mode="markers", marker={"size": 9, "color": T["bg"], "opacity": 1},
        hoverinfo="skip",
    ))

    focus_data = focus if isinstance(focus, dict) else {}
    target_name = focus_data.get("station")
    seq = focus_data.get("seq", 0)

    cur_center = (relayout or {}).get("map.center")
    cur_zoom = (relayout or {}).get("map.zoom")

    if target_name and target_name == selected and seq > 0:
        sel_row = latest[latest["estacion"] == target_name]
        if not sel_row.empty:
            cur_center = {"lat": float(sel_row["lat"].iloc[0]), "lon": float(sel_row["lon"].iloc[0])}
            cur_zoom = 8.2

    if not cur_center or cur_zoom is None:
        first = latest.iloc[0]
        cur_center = {"lat": float(first["lat"]), "lon": float(first["lon"])}
        cur_zoom = 8.2

    _base(fig, T, {"l": 0, "r": 0, "t": 0, "b": 0})
    fig.update_layout(
        map={"style": T["map"], "center": cur_center, "zoom": cur_zoom},
        uirevision=f"cam-{seq}",
    )
    return fig


def _rows_figure(n: int, T: dict, x_shared: bool = True) -> go.Figure:
    return make_subplots(rows=n, cols=1, shared_xaxes=x_shared, vertical_spacing=0.075)


def _row_title(fig: go.Figure, i: int, text: str, T: dict) -> None:
    axis = fig.layout["yaxis" if i == 1 else f"yaxis{i}"]
    fig.add_annotation(xref="paper", yref="paper", x=0, y=axis.domain[1], text=text, showarrow=False,
                       xanchor="left", yanchor="bottom", font={"size": 11, "color": T["muted"]})


def clima_series(df: pd.DataFrame, station: str, theme: str) -> go.Figure:
    T = theme_of(theme)
    st = df[df["estacion"] == station]
    net = df.groupby("timestamp").mean(numeric_only=True)
    spec = [("temp", "Temperatura (°C)"), ("humedad", "Humedad relativa (%)"), ("viento", "Viento (km/h)"),
            ("presion", "Presión (hPa)"), ("precip", "Precipitación (mm)")]
    fig = _rows_figure(len(spec), T)
    for i, (k, label) in enumerate(spec, 1):
        if k == "precip":
            fig.add_bar(x=st["timestamp"], y=st[k], marker_color=T["accent"], name=station, row=i, col=1,
                        hovertemplate="%{y:.1f}<extra>" + station + "</extra>")
        else:
            fig.add_scatter(x=net.index, y=net[k], mode="lines", line={"color": T["muted"], "width": 1, "dash": "dot"},
                            name="Promedio de la red", hovertemplate="%{y:.1f}<extra>Red</extra>", row=i, col=1)
            fig.add_scatter(x=st["timestamp"], y=st[k], mode="lines", line={"color": T["accent"], "width": 1.8},
                            name=station, hovertemplate="%{y:.1f}<extra>" + station + "</extra>", row=i, col=1)
        _row_title(fig, i, label, T)
    _axes(fig, T)
    fig.update_layout(hovermode="x unified")
    return _base(fig, T, {"l": 38, "r": 10, "t": 6, "b": 22})


def aire_series(df: pd.DataFrame, station: str, theme: str) -> go.Figure:
    T = theme_of(theme)
    st = df[df["estacion"] == station]
    spec = [("aqi", "ICA", [50, 100])] + [(k, f"{n} ({u})", [g]) for k, (n, g, u, _) in POLLUTANTS.items()
                                           if k in ("pm25", "pm10", "o3", "no2")]
    fig = _rows_figure(len(spec), T)
    for i, (k, label, guides) in enumerate(spec, 1):
        fig.add_scatter(x=st["timestamp"], y=st[k], mode="lines", line={"color": T["accent"], "width": 1.8},
                        name=label, hovertemplate="%{y:.1f}<extra>" + label + "</extra>", row=i, col=1)
        for g in guides:
            fig.add_hline(y=g, line_dash="dot", line_width=1, line_color=T["muted"], row=i, col=1)
        fig.update_yaxes(range=[0, max(float(st[k].max()), max(guides)) * 1.12], row=i, col=1)
        _row_title(fig, i, label + ("  líneas en 50 y 100" if k == "aqi" else "  línea: guía OMS"), T)
    _axes(fig, T)
    fig.update_layout(hovermode="x unified")
    return _base(fig, T, {"l": 38, "r": 10, "t": 6, "b": 22})


def heatmap(df: pd.DataFrame, theme: str) -> go.Figure:
    T = theme_of(theme)
    pivot = df.pivot(index="estacion", columns="timestamp", values="pm25")
    fig = go.Figure(go.Heatmap(
        z=pivot.values, x=pivot.columns, y=pivot.index, zmin=0, zmax=80, xgap=1, ygap=1,
        colorscale=[[0, T["line"]], [1, T["accent"]]],
        colorbar={"thickness": 8, "outlinewidth": 0, "tickfont": {"size": 10, "color": T["muted"]}, "title": {"text": "µg/m³", "font": {"size": 10}}},
        hovertemplate="%{y}<br>%{x|%d-%m %H:%M}<br>PM2.5 %{z:.1f} µg/m³<extra></extra>",
    ))
    _axes(fig, T)
    fig.update_yaxes(nticks=None, autorange="reversed", linecolor=T["line"])
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(showgrid=False)
    return _base(fig, T, {"l": 110, "r": 10, "t": 4, "b": 22})


def line_figure(x, y, theme: str, guide: float | None = None, unit: str = "") -> go.Figure:
    T = theme_of(theme)
    fig = go.Figure(go.Scatter(x=x, y=y, mode="lines", line={"color": T["accent"], "width": 1.8},
                               hovertemplate="%{y:.1f} " + unit + "<extra></extra>"))
    lo, hi = float(min(y)), float(max(y))
    if guide is not None:
        fig.add_hline(y=guide, line_dash="dot", line_width=1, line_color=T["muted"])
        lo, hi = 0.0, max(hi, guide)
    pad = (hi - lo) * 0.1 or 1
    _axes(fig, T)
    fig.update_yaxes(range=[lo - (0 if guide is not None else pad), hi + pad])
    fig.update_layout(hovermode="x")
    return _base(fig, T, {"l": 34, "r": 6, "t": 6, "b": 20})


def picked_station(click):
    """Estación elegida por un clic en el mapa o en una fila de la tabla (no_update si no hay clic válido)."""
    trig = ctx.triggered_id
    if trig is None:
        return no_update
    if isinstance(trig, dict):  # fila de la tabla
        return trig["name"] if ctx.triggered[0]["value"] else no_update
    if not click:  # mapa
        return no_update
    return click["points"][0].get("customdata", no_update)
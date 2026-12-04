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
# Ayuda contextual
# ---------------------------------------------------------------------------
def info_icon(text: str, uid: str) -> html.Span:
    """Icono 'i'. Al hacer clic, ancla el tooltip (cierre con Escape)."""
    return html.Span("i", className="info-icon", title=text,
                     **{"data-help": text, "aria-label": "Más información"})


def _attr_help(text: str | None) -> dict:
    return {"data-help": text} if text else {}


def _header_cell(i: int, h) -> html.Th:
    if isinstance(h, tuple):
        label, help_text = h
        return html.Th(html.Span(label, **{"data-help": help_text}),
                       className="" if i == 0 else "num")
    return html.Th(h, className="" if i == 0 else "num")


# ---------------------------------------------------------------------------
# Estructura
# ---------------------------------------------------------------------------
def panel(title, children, sub: str | None = None, actions=None, cls: str = "",
          help_text: str | None = None) -> html.Section:
    uid = str(uuid.uuid4())[:8]
    head = [html.H2(title, className="panel-title", **(_attr_help(help_text) if help_text else {}))]
    if help_text:
        head.append(info_icon(help_text, uid))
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
    kwargs = {"id": graph_id} if graph_id else {}
    if figure is not None:
        kwargs["figure"] = figure
    return html.Div(
        dcc.Graph(config=GRAPH_CONFIG, className="graph",
                  style={"position": "absolute", "inset": 0, "height": "100%", "width": "100%"}, **kwargs),
        className="fill",
    )


def metric(label: str, value: str, foot: str | None = None, help_text: str | None = None) -> html.Div:
    uid = str(uuid.uuid4())[:8]
    label_row = [html.Span(label, className="metric-label")]
    if help_text:
        label_row.append(info_icon(help_text, uid))
    return html.Div([
        html.Div(label_row, className="metric-label-row"),
        html.Span(value, className="metric-value"),
        html.Span(foot, className="metric-foot") if foot else None,
    ], className="metric", **(_attr_help(help_text) if help_text else {}))


def pairs(items: list[tuple[str, str]]) -> html.Dl:
    out = []
    for k, v in items:
        out += [html.Dt(k), html.Dd(v)]
    return html.Dl(out, className="pairs")


def table(header: list, rows: list[list], foot: list[list] | None = None, cls: str = "") -> html.Div:
    """Tabla de datos. Header acepta strings o tuplas (label, help_text)."""
    head = html.Thead(html.Tr([_header_cell(i, h) for i, h in enumerate(header)]))

    def cell(tag, i, c):
        return tag(c, className="" if i == 0 else "num")
    body = html.Tbody([html.Tr([cell(html.Td, i, c) for i, c in enumerate(r)]) for r in rows])
    parts = [head, body]
    if foot:
        parts.append(html.Tfoot([html.Tr([cell(html.Td, i, c) for i, c in enumerate(r)]) for r in foot]))
    return html.Div(html.Table(parts, className=f"data {cls}".strip()), className="table-wrap")


def station_table(header: list, records: list[tuple[str, list]], selected: str | None,
                  foot: list[list] | None = None, page: str = "") -> html.Div:
    head = html.Thead(html.Tr([_header_cell(i, h) for i, h in enumerate(header)]))
    rows = [html.Tr([html.Td(c, className="" if i == 0 else "num") for i, c in enumerate(cells)],
                    id={"type": "st-row", "page": page, "name": name}, n_clicks=0,
                    className="pick selected" if name == selected else "pick",
                    title=f"Abrir detalle de {name}")
            for name, cells in records]
    parts = [head, html.Tbody(rows)]
    if foot:
        parts.append(html.Tfoot([html.Tr([html.Td(c, className="" if i == 0 else "num")
                                          for i, c in enumerate(r)]) for r in foot]))
    return html.Div(html.Table(parts, className="data"), className="table-wrap")


def label_unit(name: str, unit: str) -> list:
    return [name, html.Span(f" {unit}", className="unit")]


# ---------------------------------------------------------------------------
# Tablas de estadísticos — con definiciones interpretativas por columna
# ---------------------------------------------------------------------------
def clima_stats(series: pd.DataFrame, rows_spec) -> html.Div:
    header = [
        "Variable",
        ("Actual", "El valor más reciente. Es la foto del ahora, no un promedio."),
        ("Δ 1 h", "Cuánto cambió respecto a la hora anterior. Positivo = subió, negativo = bajó. Sirve para saber si la situación se está moviendo rápido."),
        ("Mín.", "El valor más bajo de las últimas 24 h. Junto con el máximo, define el rango que realmente se vivió."),
        ("Máx.", "El valor más alto de las últimas 24 h. Si se aleja mucho de la media, hubo un pico puntual."),
        ("Media", "El comportamiento típico de las 24 h. Se deja arrastrar por valores extremos; por eso conviene leerla junto a la mediana."),
        ("Mediana", "El punto medio real: la mitad de las horas estuvo por debajo, la mitad por encima. Si difiere mucho de la media, hubo picos que distorsionan el promedio."),
        ("Desv. est.", "Cuánto varía entre hora y hora. Baja = condiciones estables; alta = cambios bruscos en el día."),
        ("Tend. 6 h", "Velocidad y dirección del cambio reciente, en unidades por hora. Positiva = está subiendo; negativa = está bajando. No es una predicción, es la pendiente de lo ya ocurrido."),
    ]
    rows = []
    for key, name, unit, d in rows_spec:
        s = summarize(series[key])
        rows.append([label_unit(name, unit), num(s["actual"], d), signed(s["delta"], d), num(s["min"], d),
                     num(s["max"], d), num(s["mean"], d), num(s["median"], d), num(s["std"], d + 1),
                     signed(s["slope"], d + 1)])
    return table(header, rows)


def aire_stats(series: pd.DataFrame, alert_aqi: int) -> html.Div:
    header = [
        "Indicador",
        ("Actual", "Lectura más reciente del contaminante."),
        ("Guía OMS", "Límite recomendado por la OMS para 24 h. No es un umbral legal: es un criterio de salud pública basado en evidencia epidemiológica."),
        ("% de la guía", "Cuántas veces cabe la guía en el valor actual. 100 % = justo en el límite. 200 % = el doble de lo recomendado. Sobre 100 % ya hay riesgo aunque el número absoluto parezca pequeño."),
        ("Mín.", "Valor más bajo de las últimas 24 h."),
        ("Máx.", "Valor más alto de las últimas 24 h. Marca la peor hora, no la exposición típica."),
        ("Media", "Comportamiento típico. Si está sobre la guía, no fue un pico: la exposición fue continua durante buena parte del día."),
        ("Mediana", "El valor de la hora 'del medio'. Si difiere mucho de la media, los picos inflan el promedio y la exposición típica fue menor."),
        ("P95", "El valor que solo supera el 5 % de las horas. Aproxima el 'pico habitual': no el extremo aislado, pero sí el peor nivel que se repite."),
        ("Horas sobre guía", "Cuántas de las últimas 24 h se pasó del límite. Importa más que un valor aislado: exposición acumulada = efecto sobre la salud."),
    ]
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
            num(s["min"], d), num(s["max"], d), num(s["mean"], d), num(s["median"], d), num(s["p95"], d),
            str(over),
        ])
    return table(header, rows)


# ---------------------------------------------------------------------------
# Figuras
# ---------------------------------------------------------------------------
def _base(fig: go.Figure, T: dict, margin: dict) -> go.Figure:
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", autosize=True, showlegend=False,
        font={"family": FONT, "color": T["fg"], "size": 11}, margin=margin,
        hoverlabel={"bgcolor": T["bg"], "bordercolor": T["line"],
                    "font": {"family": FONT, "color": T["fg"], "size": 12}},
        uirevision="keep",
    )
    return fig


def _axes(fig: go.Figure, T: dict) -> None:
    fig.update_xaxes(gridcolor=T["line"], zeroline=False, linecolor=T["line"],
                     tickfont={"size": 10, "color": T["muted"]})
    fig.update_yaxes(gridcolor=T["line"], zeroline=False, showline=False, nticks=3,
                     tickfont={"size": 10, "color": T["muted"]})


def _heat_color(aqi: float) -> str:
    if aqi <= 50:
        return "rgba(46, 204, 113, 0.16)"
    if aqi <= 100:
        return "rgba(241, 196, 15, 0.22)"
    if aqi <= 150:
        return "rgba(230, 126, 34, 0.26)"
    return "rgba(231, 76, 60, 0.28)"


def _thermal_grid(latest: pd.DataFrame, n: int = 22) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    lats = latest["lat"].to_numpy(dtype=float)
    lons = latest["lon"].to_numpy(dtype=float)
    temps = latest["temp"].to_numpy(dtype=float)
    pad = 0.8
    grid_lat = np.linspace(lats.min() - pad, lats.max() + pad, n)
    grid_lon = np.linspace(lons.min() - pad, lons.max() + pad, n)
    glon, glat = np.meshgrid(grid_lon, grid_lat)
    d2 = (glat[..., None] - lats) ** 2 + (glon[..., None] - lons) ** 2 + 1e-4
    w = 1.0 / d2
    z = np.sum(w * temps, axis=-1) / np.sum(w, axis=-1)
    return glat.ravel(), glon.ravel(), z.ravel()

def _wind_arrows_trace(latest: pd.DataFrame, T: dict, n: int = 14) -> go.Scattermap:
    lats = latest["lat"].to_numpy(dtype=float)
    lons = latest["lon"].to_numpy(dtype=float)
    ws = latest["viento"].to_numpy(dtype=float)
    wd = latest["viento_dir"].to_numpy(dtype=float)

    lat_rng = float(lats.max() - lats.min())
    lon_rng = float(lons.max() - lons.min())
    pad_lat = max(0.1, lat_rng * 0.02)
    pad_lon = max(0.1, lon_rng * 0.02)
    grid_lat = np.linspace(lats.min() - pad_lat, lats.max() + pad_lat, n)
    grid_lon = np.linspace(lons.min() - pad_lon, lons.max() + pad_lon, n)
    glon, glat = np.meshgrid(grid_lon, grid_lat)

    d2 = (glat[..., None] - lats) ** 2 + (glon[..., None] - lons) ** 2 + 1e-6
    w = 1.0 / d2
    w = w / w.sum(axis=-1, keepdims=True)

    # Máscara: solo dibujar flechas a menos de ~0.8° de una estación (evita el océano)
    nearest_dist = np.sqrt(np.min(d2, axis=-1))
    mask = nearest_dist < 0.8

    spd = np.sum(w * ws, axis=-1)
    sin_m = np.sum(w * np.sin(np.radians(wd)), axis=-1)
    cos_m = np.sum(w * np.cos(np.radians(wd)), axis=-1)
    dir_from = (np.degrees(np.arctan2(sin_m, cos_m)) + 360) % 360
    toward = (dir_from + 180) % 360

    # Largo proporcional al span total del mapa (funciona en país y región)
    span = max(lat_rng, lon_rng)
    arrow_max = max(0.05, span * 0.035)   # 3.5% del span
    length = arrow_max * np.clip(spd / 35.0, 0.2, 1.0)
    coslat = np.cos(np.radians(glat))
    dx = length * np.sin(np.radians(toward)) / np.maximum(coslat, 0.2)
    dy = length * np.cos(np.radians(toward))

    xs, ys = [], []
    for i in range(n):
        for j in range(n):
            if not mask[i, j]:
                continue
            xs.extend([glon[i, j], glon[i, j] + dx[i, j], None])
            ys.extend([glat[i, j], glat[i, j] + dy[i, j], None])

    return go.Scattermap(
        lon=xs, lat=ys, mode="lines",
        line={"color": T["accent"], "width": 1.6},
        hoverinfo="skip", showlegend=False,
    )


def map_figure(latest: pd.DataFrame, theme: str, selected: str | None, mode: str,
               focus: dict | None = None, relayout: dict | None = None,
               show_labels: bool = True) -> go.Figure:
    T = theme_of(theme)
    fig = go.Figure()

    if mode == "clima":
        z_vals = latest["temp"]
        zmin, zmax = 0, 35
        colorscale = [
            [0.00, "#102a83"], [0.15, "#1f6feb"], [0.30, "#38bdf8"],
            [0.45, "#34d399"], [0.60, "#a3e635"], [0.75, "#f59e0b"],
            [0.90, "#ea580c"], [1.00, "#dc2626"],
        ]
        unit = "°C"
        hover = [
            f"<b>{e}</b><br>Temp: <b>{t:.1f} °C</b> · Hum: {h:.0f}%<br>"
            f"Viento: {w:.0f} km/h desde {d:.0f}°<br>"
            f"Presión: {pr:.0f} hPa · ICA: {int(a)}"
            for e, t, h, w, d, pr, a in zip(
                latest["estacion"], latest["temp"], latest["humedad"],
                latest["viento"], latest["viento_dir"], latest["presion"], latest["aqi"]
            )
        ]
    else:
        z_vals = latest["aqi"]
        zmin, zmax = 0, 200
        colorscale = [
            [0.00, "#2ecc71"], [0.25, "#2ecc71"],
            [0.251, "#f1c40f"], [0.50, "#f1c40f"],
            [0.501, "#e67e22"], [0.75, "#e67e22"],
            [0.751, "#e74c3c"], [1.00, "#e74c3c"],
        ]
        unit = "ICA"
        hover = [
            f"<b>{e}</b><br>ICA: <b>{int(a)}</b> ({aqi_category(a)['label']})<br>"
            f"PM2.5: {p25:.1f} µg/m³ · Viento: {w:.0f} km/h<br>"
            f"Temp: {t:.1f} °C · Hum: {h:.0f}%"
            for e, a, p25, w, t, h in zip(
                latest["estacion"], latest["aqi"], latest["pm25"],
                latest["viento"], latest["temp"], latest["humedad"]
            )
        ]

    if _COMUNAS_GEO is not None:
        fig.add_trace(go.Choroplethmap(
            geojson=_COMUNAS_GEO,
            locations=latest["estacion"],
            featureidkey="properties.Comuna",
            z=z_vals,
            zmin=zmin, zmax=zmax,
            colorscale=colorscale,
            marker={"opacity": 0.55, "line": {"width": 0.4, "color": T["line"]}},
            showscale=True,
            colorbar={
                "x": 0.02, "y": 0.98, "len": 0.28, "thickness": 10,
                "xanchor": "left", "yanchor": "top",
                "title": {"text": unit, "side": "top",
                          "font": {"size": 11, "color": T["fg"]}},
                "tickfont": {"size": 10, "color": T["muted"]},
                "outlinewidth": 0, "bgcolor": "rgba(0,0,0,0)",
            },
            hovertext=hover, hoverinfo="text",
        ))

    fig.add_trace(_wind_arrows_trace(latest, T, n=14 if len(latest) > 20 else 10))

    # Solo dibujar puntos/labels en vista regional
    if show_labels:
        is_sel = [e == selected for e in latest["estacion"]]
        if mode == "clima":
            labels = [f"{e} {t:.1f}°" if s else f"{t:.1f}°"
                      for e, t, s in zip(latest["estacion"], latest["temp"], is_sel)]
        else:
            labels = [f"{e} {int(a)}" if s else f"{int(a)}"
                      for e, a, s in zip(latest["estacion"], latest["aqi"], is_sel)]

        fig.add_trace(go.Scattermap(
            lat=latest["lat"], lon=latest["lon"], mode="markers+text",
            customdata=latest["estacion"],
            marker={"size": [16 if s else 11 for s in is_sel], "color": T["accent"], "opacity": 1},
            text=labels, textposition="top center",
            textfont={"family": FONT, "size": 11, "color": T["fg"]},
            hovertext=hover, hoverinfo="text",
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
        lat_rng = float(latest["lat"].max() - latest["lat"].min())
        lon_rng = float(latest["lon"].max() - latest["lon"].min())
        cur_center = {"lat": float(latest["lat"].mean()), "lon": float(latest["lon"].mean())}
        span = max(lat_rng, lon_rng * 0.7)
        if span < 0.3:
            cur_zoom = 10.5
        elif span < 1:
            cur_zoom = 8.5
        elif span < 3:
            cur_zoom = 7
        elif span < 8:
            cur_zoom = 5
        else:
            cur_zoom = 4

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
    spec = [("temp", "Temperatura (°C)"), ("humedad", "Humedad relativa (%)"),
            ("viento", "Viento (km/h)"), ("presion", "Presión (hPa)"),
            ("precip", "Precipitación (mm)")]
    fig = _rows_figure(len(spec), T)
    for i, (k, label) in enumerate(spec, 1):
        if k == "precip":
            fig.add_bar(x=st["timestamp"], y=st[k], marker_color=T["accent"], name=station,
                        row=i, col=1, hovertemplate="%{y:.1f}<extra>" + station + "</extra>")
        else:
            fig.add_scatter(x=net.index, y=net[k], mode="lines",
                            line={"color": T["muted"], "width": 1, "dash": "dot"},
                            name="Promedio de la red", row=i, col=1,
                            hovertemplate="%{y:.1f}<extra>Red</extra>")
            fig.add_scatter(x=st["timestamp"], y=st[k], mode="lines",
                            line={"color": T["accent"], "width": 1.8}, name=station,
                            row=i, col=1, hovertemplate="%{y:.1f}<extra>" + station + "</extra>")
        _row_title(fig, i, label, T)
    _axes(fig, T)
    fig.update_layout(hovermode="x unified")
    return _base(fig, T, {"l": 38, "r": 10, "t": 6, "b": 22})


def aire_series(df: pd.DataFrame, station: str, theme: str) -> go.Figure:
    T = theme_of(theme)
    st = df[df["estacion"] == station]
    spec = [("aqi", "ICA", [50, 100])] + [
        (k, f"{n} ({u})", [g]) for k, (n, g, u, _) in POLLUTANTS.items() if k in ("pm25", "pm10", "o3", "no2")
    ]
    fig = _rows_figure(len(spec), T)
    for i, (k, label, guides) in enumerate(spec, 1):
        fig.add_scatter(x=st["timestamp"], y=st[k], mode="lines",
                        line={"color": T["accent"], "width": 1.8}, name=label,
                        row=i, col=1, hovertemplate="%{y:.1f}<extra>" + label + "</extra>")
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
        colorbar={"thickness": 8, "outlinewidth": 0,
                  "tickfont": {"size": 10, "color": T["muted"]},
                  "title": {"text": "µg/m³", "font": {"size": 10}}},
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
    trig = ctx.triggered_id
    if trig is None:
        return no_update
    if isinstance(trig, dict):
        return trig["name"] if ctx.triggered[0]["value"] else no_update
    if not click:
        return no_update
    return click["points"][0].get("customdata", no_update)

def wind_arrows_figure(latest: pd.DataFrame, theme: str, n: int = 8,
                       focus: dict | None = None, relayout: dict | None = None) -> go.Figure:
    """Mapa con polígonos de comunas y flechas de viento interpoladas por IDW."""
    T = theme_of(theme)
    fig = go.Figure()

    # Polígonos neutros para dar contexto geográfico
    if _COMUNAS_GEO is not None:
        fig.add_trace(go.Choroplethmap(
            geojson=_COMUNAS_GEO,
            locations=latest["estacion"],
            featureidkey="properties.Comuna",
            z=[1] * len(latest),
            colorscale=[[0, T["bg"]], [1, T["bg"]]],
            showscale=False,
            marker={"opacity": 0.10, "line": {"width": 0.6, "color": T["line"]}},
            hoverinfo="skip",
        ))

    # Grilla de flechas
    lats = latest["lat"].to_numpy(dtype=float)
    lons = latest["lon"].to_numpy(dtype=float)
    ws = latest["viento"].to_numpy(dtype=float)
    wd = latest["viento_dir"].to_numpy(dtype=float)

    pad = 0.35
    grid_lat = np.linspace(lats.min() - pad, lats.max() + pad, n)
    grid_lon = np.linspace(lons.min() - pad, lons.max() + pad, n)
    glon, glat = np.meshgrid(grid_lon, grid_lat)

    d2 = (glat[..., None] - lats) ** 2 + (glon[..., None] - lons) ** 2 + 1e-6
    w = 1.0 / d2
    w = w / w.sum(axis=-1, keepdims=True)

    spd = np.sum(w * ws, axis=-1)
    sin_m = np.sum(w * np.sin(np.radians(wd)), axis=-1)
    cos_m = np.sum(w * np.cos(np.radians(wd)), axis=-1)
    dir_from = (np.degrees(np.arctan2(sin_m, cos_m)) + 360) % 360
    toward = (dir_from + 180) % 360

    max_len = 0.12
    length = max_len * np.clip(spd / 40.0, 0.25, 1.0)
    coslat = np.cos(np.radians(glat))
    dx = length * np.sin(np.radians(toward)) / np.maximum(coslat, 0.2)
    dy = length * np.cos(np.radians(toward))

    xs, ys = [], []
    for i in range(n):
        for j in range(n):
            xs.extend([glon[i, j], glon[i, j] + dx[i, j], None])
            ys.extend([glat[i, j], glat[i, j] + dy[i, j], None])

    fig.add_trace(go.Scattermap(
        lon=xs, lat=ys, mode="lines",
        line={"color": T["accent"], "width": 1.6},
        hoverinfo="skip", showlegend=False,
    ))

    # Estaciones como puntos de referencia
    fig.add_trace(go.Scattermap(
        lat=latest["lat"], lon=latest["lon"], mode="markers",
        marker={"size": 7, "color": T["accent"], "opacity": 0.9},
        hovertext=[f"<b>{e}</b><br>Viento: {v:.0f} km/h desde {d:.0f}°"
                   for e, v, d in zip(latest["estacion"], latest["viento"], latest["viento_dir"])],
        hoverinfo="text", showlegend=False,
    ))

    focus_data = focus if isinstance(focus, dict) else {}
    seq = focus_data.get("seq", 0)
    center = {"lat": float(glat.mean()), "lon": float(glon.mean())}
    zoom = 8.0

    cur_center = (relayout or {}).get("map.center")
    cur_zoom = (relayout or {}).get("map.zoom")
    if cur_center and cur_zoom is not None:
        center, zoom = cur_center, cur_zoom

    _base(fig, T, {"l": 0, "r": 0, "t": 0, "b": 0})
    fig.update_layout(map={"style": T["map"], "center": center, "zoom": zoom},
                      uirevision=f"wind-{seq}")
    return fig
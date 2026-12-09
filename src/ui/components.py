"""Componentes reutilizables: tablas, bloques de texto y figuras de Plotly (tema claro y oscuro)."""
from __future__ import annotations

import json
import uuid
from functools import lru_cache
from urllib.parse import quote

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from dash import ctx, dcc, html, no_update
from plotly.subplots import make_subplots

from src.dominio.aqi import POLLUTANTS
from src.dominio.stats import summarize
from src.paths import COMUNAS_GEOJSON

THEMES = {
    "light": {"bg": "#ffffff", "fg": "#1d1f21", "muted": "#6b7076", "line": "#e1e3e6",
              "accent": "#35557a", "map": "carto-positron"},
    "dark": {"bg": "#1a1c1f", "fg": "#e3e5e8", "muted": "#8b9097", "line": "#2a2d31",
             "accent": "#8fa9c9", "map": "carto-darkmatter"},
}
FONT = "Source Sans 3, system-ui, sans-serif"
GRAPH_CONFIG = {"displayModeBar": False, "responsive": True}
_GEOJSON_PATH = COMUNAS_GEOJSON


def _slim(c, nd: int = 4):
    """Redondea coordenadas (4 decimales ≈ 11 m) y quita puntos consecutivos repetidos que quedan al redondear."""
    if not c:
        return c
    if isinstance(c[0], (int, float)):
        return [round(c[0], nd), round(c[1], nd)]
    if isinstance(c[0][0], (int, float)):  # anillo
        out: list = []
        for pt in c:
            q = [round(pt[0], nd), round(pt[1], nd)]
            if not out or q != out[-1]:
                out.append(q)
        return out if len(out) >= 4 else [[round(p[0], nd), round(p[1], nd)] for p in c]
    return [_slim(x, nd) for x in c]


def _load_geojson() -> dict | None:
    if not _GEOJSON_PATH.exists():
        return None
    g = json.loads(_GEOJSON_PATH.read_text(encoding="utf-8"))
    for f in g["features"]:
        f["geometry"]["coordinates"] = _slim(f["geometry"]["coordinates"])
    return g


# El archivo trae 14 decimales y todo Chile (≈3 MB); cada figura del mapa lo reenviaba entero al navegador.
_COMUNAS_GEO = _load_geojson()


@lru_cache(maxsize=64)
def _geojson_for(names: frozenset) -> dict:
    """Solo los polígonos de las comunas que se están dibujando (la región), cacheado."""
    return {"type": "FeatureCollection",
            "features": [f for f in _COMUNAS_GEO["features"] if f["properties"].get("Comuna") in names]}

def _nrm(s) -> str:
    """Nombre sin tildes ni mayúsculas, para comparar comunas entre fuentes."""
    import unicodedata
    return " ".join("".join(c for c in unicodedata.normalize("NFD", str(s)) if unicodedata.category(c) != "Mn").lower().split())

def theme_of(value: str | None) -> dict:
    return THEMES.get(value or "light", THEMES["light"])

def num(v: float, d: int = 1) -> str:
    if v is None or v != v:   # NaN: dato que no existe (p. ej. una estación que no mide MP10)
        return "\u2013"
    return f"{v:.{d}f}".replace("-", "\u2212")

def signed(v: float, d: int = 1) -> str:
    if v is None or v != v:
        return "\u2013"
    if round(v, d) == 0:
        return num(0, d)
    return f"{v:+.{d}f}".replace("-", "\u2212")

def dual(brief, tech) -> html.Span:
    return html.Span([html.Span(brief, className="brief"), html.Span(tech, className="tech")])

def dn(v: float, d: int = 3) -> html.Span:
    return html.Span(num(v, d), className="tech")

def ds(v: float, d: int = 3) -> html.Span:
    return html.Span(signed(v, d), className="tech")

def st_href(page: str, name: str) -> str:
    return f"/{page}?est={quote(name)}"

def st_link(page: str, name: str, text: str | None = None) -> dcc.Link:
    return dcc.Link(text or name, href=st_href(page, name), className="st-link")

def info_icon(text: str, uid: str) -> html.Span:
    # sin atributo title: el navegador mostraría su tooltip nativo encima del de contextual-help.js
    return html.Span("i", className="info-icon", **{"data-help": text, "aria-label": "Más información"})

def _attr_help(text: str | None) -> dict:
    return {"data-help": text} if text else {}

def _header_cell(i: int, h) -> html.Th:
    if isinstance(h, tuple):
        label, kind = h[0], h[1] if len(h) > 1 else ""
        cls_name = ("" if i == 0 else "num") + (" tech" if kind == "tech" else "")
        return html.Th(label, className=cls_name.strip())
    return html.Th(h, className="" if i == 0 else "num")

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

def metric(label: str, value: str, foot: str | None = None, href: str | None = None, tip: str | None = None) -> html.Div:
    inner = html.Div([
        html.Div([html.Span(label, className="metric-label"), html.Span("→", className="metric-go")], className="metric-label-row"),
        html.Span(value, className="metric-value"),
        html.Span(foot, className="metric-foot") if foot else None,
    ], className="metric", **({"data-tip": tip} if tip else {}))
    if href:
        return dcc.Link(inner, href=href, className="metric-cell")
    return html.Div(inner, className="metric-cell")

def pairs(items: list[tuple[str, str]]) -> html.Dl:
    out = []
    for item in items:
        k, v = item[0], item[1]
        is_tech = len(item) > 2 and item[2] == "tech"
        cls = "tech" if is_tech else ""
        out += [html.Dt(k, className=cls), html.Dd(v, className=cls)]
    return html.Dl(out, className="pairs")

def table(header: list, rows: list[list], foot: list[list] | None = None, cls: str = "") -> html.Div:
    def is_tech(h): return isinstance(h, tuple) and len(h) > 1 and h[1] == "tech"
    
    head = html.Thead(html.Tr([
        html.Th(h[0] if is_tech(h) else h, className=("num tech" if is_tech(h) else "num") if i > 0 else ("tech" if is_tech(h) else ""))
        for i, h in enumerate(header)
    ]))
    body = html.Tbody([
        html.Tr([
            html.Td(c, className=(("num " if i > 0 else "") + ("tech" if is_tech(h) else "")).strip())
            for i, (h, c) in enumerate(zip(header, r))
        ]) for r in rows
    ])
    parts = [head, body]
    if foot:
        parts.append(html.Tfoot([
            html.Tr([
                html.Td(c, className=(("num " if i > 0 else "") + ("tech" if is_tech(h) else "")).strip())
                for i, (h, c) in enumerate(zip(header, r))
            ]) for r in foot
        ]))
    return html.Div(html.Table(parts, className=f"data {cls}".strip()), className="table-wrap")

def station_table(header: list, records: list[tuple[str, list]], selected: str | None,
                  foot: list[list] | None = None, page: str = "", tip_mode: bool = True, link_page: str | None = None) -> html.Div:
    def is_tech(h): return isinstance(h, tuple) and len(h) > 1 and h[1] == "tech"
    
    head = html.Thead(html.Tr([
        html.Th(h[0] if is_tech(h) else h, className=("num tech" if is_tech(h) else "num") if i > 0 else ("tech" if is_tech(h) else ""))
        for i, h in enumerate(header)
    ]))
    
    rows = []
    for name, cells in records:
        row_kwargs = {
            "id": {"type": "st-row", "page": page, "name": name},
            "n_clicks": 0,
            "className": "pick selected" if name == selected else "pick",
        }
        if tip_mode:
            row_kwargs["data-tip"] = f"st:{page}:{name}"
        
        tds = []
        for i, (h, c) in enumerate(zip(header, cells)):
            cls_name = ("num " if i > 0 else "") + ("tech" if is_tech(h) else "")
            if link_page and i == 0:
                c = dcc.Link(c, href=st_href(link_page, name), className="link")
            tds.append(html.Td(c, className=cls_name.strip()))
        rows.append(html.Tr(tds, **row_kwargs))
    
    parts = [head, html.Tbody(rows)]
    if foot:
        parts.append(html.Tfoot([
            html.Tr([
                html.Td(c, className=(("num " if i > 0 else "") + ("tech" if is_tech(h) else "")).strip())
                for i, (h, c) in enumerate(zip(header, r))
            ]) for r in foot
        ]))
    return html.Div(html.Table(parts, className="data"), className="table-wrap")

def label_unit(name: str, unit: str) -> list:
    return [name, html.Span(f" {unit}", className="unit")]

def clima_stats(series: pd.DataFrame, rows_spec) -> html.Div:
    """
    Tabla de estadísticos de 24 h diseñada para lectura operativa.

    Vista resumen (default):
      Variable | Actual | Δ | Mín. 24 h | Máx. 24 h
      — lo que cambia una decisión (llevar abrigo, alertar por helada).

    Vista técnica (Shift / botón Detalle):
      añade Media y Tend. 6 h. La tendencia es la pendiente de las últimas 6 h;
      en ciclos diarios refleja el ciclo natural, no una anomalía. Va con asterisco.

    Casos especiales:
      · Presión: Δ es 3 h, no 1 h. Una caída brusca en 3 h es el mejor indicador
        de tormenta. En 1 h casi no se nota.
      · Precipitación: se muestra acumulado, horas con lluvia e intensidad máxima.
        Min/media/mediana/máx de 24 h no aportan (siempre serán 0 en días secos).
    """
    header = [
        "Variable", "Actual", "Δ", "Mín. 24 h", "Máx. 24 h",
        ("Media", "tech"), ("Tend. 6 h*", "tech"),
    ]
    rows = []
    for key, name, unit, d in rows_spec:
        if key == "precip":
            continue  # se maneja aparte
        s = summarize(series[key])
        if key == "presion" and len(series) >= 4:
            # Δ 3 h para presión: mejor indicador de cambio de tiempo
            delta = float(series["presion"].iloc[-1] - series["presion"].iloc[-4])
        else:
            delta = s["delta"]
        rows.append([
            label_unit(name, unit),
            num(s["actual"], d),
            signed(delta, d),
            num(s["min"], d),
            num(s["max"], d),
            num(s["mean"], d),
            signed(s["slope"], d + 1),
        ])

    # Fila de precipitación: solo lo que importa
    last24 = series["precip"].iloc[-24:]
    acum = float(last24.sum())
    horas = int((last24 > 0).sum())
    imax = float(last24.max())
    rows.append([
        label_unit("Precipitación", "mm"),
        f"{acum:.1f}",
        "—",
        f"{horas} h lluvia",
        f"{imax:.1f} mm/h",
        "—", "—",
    ])
    return table(header, rows)

def aire_stats(series: pd.DataFrame, alert_aqi: int) -> html.Div:
    header = [
        "Indicador", "Actual", "Guía OMS", "% de la guía",
        ("Mín.", "tech"), ("Máx.", "tech"), ("Media", "tech"), ("Mediana", "tech"), ("P95", "tech"), ("Horas sobre guía", "tech"),
    ]
    s = summarize(series["aqi"])
    over = int((series["aqi"].iloc[-24:] > alert_aqi).sum())
    rows = [[label_unit("ICA", ""), num(s["actual"], 0), "\u2014", "\u2014", num(s["min"], 0), num(s["max"], 0),
             num(s["mean"], 0), num(s["median"], 0), num(s["p95"], 0), str(over)]]
    for key, (name, guide, unit, d) in POLLUTANTS.items():
        if series[key].isna().all():
            continue  # esta estación no mide el contaminante
        s = summarize(series[key])
        pct = s["actual"] / guide * 100
        over = int((series[key].iloc[-24:] > guide).sum())
        rows.append([
            label_unit(name, unit), num(s["actual"], d), num(guide, 0 if guide >= 10 else 1),
            html.Span(f"{pct:.0f} %", className="over" if pct > 100 else ""),
            num(s["min"], d), num(s["max"], d), num(s["mean"], d), num(s["median"], d), num(s["p95"], d), str(over),
        ])
    return table(header, rows)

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

from src.datos.geo import main_body as _main_body


def _wind_arrows_from_points(wind: pd.DataFrame, T: dict) -> go.Scattermap:
    """Flechas de viento sobre los puntos de la grilla de Open-Meteo (una flecha por celda, sin interpolar).

    La dirección de la API es "desde dónde sopla"; la flecha apunta hacia donde va (+180°). Largo proporcional a la
    velocidad (calma <0,5 km/h no se dibuja) y limitado a ~90 % de la celda para que no se solapen. Cada flecha
    queda centrada en su punto y lleva punta de 2 trazos.
    """
    from src.datos.viento import GRID_DEG

    w = wind[wind["speed_kmh"] >= 0.5]
    lat = w["lat"].to_numpy(float)
    lon = w["lon"].to_numpy(float)
    toward = np.radians((w["dir_deg"].to_numpy(float) + 180.0) % 360.0)
    length = GRID_DEG * 0.9 * np.clip(w["speed_kmh"].to_numpy(float) / 40.0, 0.25, 1.0)   # grados de latitud
    coslat = np.maximum(np.cos(np.radians(lat)), 0.2)

    def seg(angle, size, cos_lat):
        """Desplazamiento (en lon, en lat) de un trazo de `size` grados de latitud hacia `angle` (rad)."""
        return size * np.sin(angle) / cos_lat, size * np.cos(angle)

    dx, dy = seg(toward, length, coslat)
    tail_lon, tail_lat = lon - dx / 2, lat - dy / 2
    tip_lon, tip_lat = lon + dx / 2, lat + dy / 2
    xs: list = []
    ys: list = []
    for i in range(len(lat)):
        xs += [float(tail_lon[i]), float(tip_lon[i]), None]
        ys += [float(tail_lat[i]), float(tip_lat[i]), None]
        for turn in (np.radians(150.0), np.radians(-150.0)):                # dos trazos que forman la punta
            hx, hy = seg(toward[i] + turn, length[i] * 0.35, coslat[i])
            xs += [float(tip_lon[i]), float(tip_lon[i] + hx), None]
            ys += [float(tip_lat[i]), float(tip_lat[i] + hy), None]
    return go.Scattermap(lon=xs, lat=ys, mode="lines", line={"color": T["accent"], "width": 1.8},
                         hoverinfo="skip", showlegend=False)


def map_figure(latest: pd.DataFrame, theme: str, selected: str | None, mode: str,
               focus: dict | None = None, relayout: dict | None = None,
               show_labels: bool = True, wind: pd.DataFrame | None = None) -> go.Figure:
    """`wind`: puntos de viento de Open-Meteo (lat, lon, speed_kmh, dir_deg) o None para no dibujar flechas."""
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

    # Datos reales: cada punto es una estación y su comuna (columna `comuna`) se pinta solo si tiene estación.
    # Simulado: la «estación» es el nombre de la comuna y se pintan todas las del catálogo.
    por_comuna = "comuna" in latest.columns
    loc, geo_z, geo_names = latest["estacion"], z_vals, frozenset(latest["estacion"])
    if por_comuna and _COMUNAS_GEO is not None:
        nombres = {_nrm(f["properties"]["Comuna"]): f["properties"]["Comuna"] for f in _COMUNAS_GEO["features"]}
        loc = latest["comuna"].map(lambda c: nombres.get(_nrm(c)))
        ok = loc.notna()
        loc, geo_z, geo_names = loc[ok], z_vals[ok], frozenset(loc[ok])

    if _COMUNAS_GEO is not None and len(loc):
        fig.add_trace(go.Choroplethmap(
            geojson=_geojson_for(geo_names),
            locations=loc,
            featureidkey="properties.Comuna",
            z=geo_z,
            zmin=zmin, zmax=zmax,
            colorscale=colorscale,
            marker={"opacity": 0.55, "line": {"width": 0.4, "color": T["line"]}},
            showscale=True,
            colorbar={
                "x": 0.98, "xanchor": "right",
                "y": 0.98, "yanchor": "top",
                "len": 0.22, "thickness": 10,
                "title": {"text": unit, "side": "top", "font": {"size": 11, "color": T["fg"]}},
                "tickfont": {"size": 10, "color": T["muted"]},
                "outlinewidth": 0, "bgcolor": "rgba(0,0,0,0)",
            },
            hovertemplate="<extra></extra>",
        ))

    if wind is not None and not wind.empty:
        fig.add_trace(_wind_arrows_from_points(wind, T))

    is_sel = [e == selected for e in latest["estacion"]]
    has_st = latest["has_station"].tolist() if "has_station" in latest else [True] * len(latest)
    # tamaño: seleccionada > con estación > modelada (IDW), para que el mapa muestre de dónde sale cada dato
    sizes = [16 if s else (12 if h else 8) for s, h in zip(is_sel, has_st)]
    if por_comuna:   # que una estación sin polígono (comuna que no calza con el mapa) igual muestre su valor
        mk = {"color": list(z_vals), "colorscale": colorscale, "cmin": zmin, "cmax": zmax}
    else:
        mk = {"color": T["accent"]}

    if show_labels:
        if mode == "clima":
            labels = [f"{e} {t:.1f}°" if s else f"{t:.1f}°"
                      for e, t, s in zip(latest["estacion"], latest["temp"], is_sel)]
        else:
            labels = [f"{e} {int(a)}" if s else f"{int(a)}"
                      for e, a, s in zip(latest["estacion"], latest["aqi"], is_sel)]

        fig.add_trace(go.Scattermap(
            lat=latest["lat"], lon=latest["lon"], mode="markers+text",
            customdata=latest["estacion"],
            marker={"size": sizes, "opacity": 1, **mk},
            text=labels, textposition="top center",
            textfont={"family": FONT, "size": 11, "color": T["fg"]},
            hovertemplate="<extra></extra>",
        ))
    else:
        fig.add_trace(go.Scattermap(
            lat=latest["lat"], lon=latest["lon"], mode="markers",
            customdata=latest["estacion"],
            marker={"size": sizes, "opacity": 1, **mk},
            hovertemplate="<extra></extra>",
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
        body = latest[_main_body(latest)]
        lat_rng = float(body["lat"].max() - body["lat"].min())
        lon_rng = float(body["lon"].max() - body["lon"].min())
        cur_center = {"lat": float(body["lat"].mean()), "lon": float(body["lon"].mean())}
        span = max(lat_rng, lon_rng * 0.7)
        if span < 0.3: cur_zoom = 10.5
        elif span < 1: cur_zoom = 8.5
        elif span < 3: cur_zoom = 7
        elif span < 8: cur_zoom = 5
        else: cur_zoom = 4

    _base(fig, T, {"l": 0, "r": 0, "t": 0, "b": 0})
    fig.update_layout(
        map={"style": T["map"], "center": cur_center, "zoom": cur_zoom},
        uirevision=f"cam-{seq}",
    )
    return fig

# ... el resto de las funciones de gráficos (clima_series, aire_series, etc.) quedan igual ...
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
        (k, f"{n} ({u})", [g]) for k, (n, g, u, _) in POLLUTANTS.items()
        if k in ("pm25", "pm10", "o3", "no2") and st[k].notna().any()   # sin filas vacías para lo que la estación no mide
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

def daily_range_figure(df: pd.DataFrame, col: str, theme: str, unit: str = "°C") -> go.Figure:
    """Gráfico estilo noticiero: barra de rango con el mín y máx por día."""
    if df.empty:
        return go.Figure()

    fg = "#ffffff" if theme == "dark" else "#1c221a"
    grid_color = "rgba(255,255,255,0.1)" if theme == "dark" else "rgba(0,0,0,0.05)"
    
    fig = go.Figure()

    # Colores de fondo según tipo (más brillantes en dark)
    bg_colors = []
    for t in df["tipo"]:
        if t == "pasado": bg_colors.append("#9ca3af" if theme == "light" else "#4b5563")
        elif t == "hoy": bg_colors.append("#2e9e5b")
        else: bg_colors.append("#f59e0b")

    # Barra del rango
    fig.add_trace(go.Bar(
        x=df["label"],
        y=df["max"] - df["min"],
        base=df["min"],
        marker_color=bg_colors,
        opacity=0.6,
        width=0.4, # Barra más estilizada
        hoverinfo="skip",
        showlegend=False,
    ))

    # Puntos y textos
    for tipo, c_max, c_min in [("pasado", "#f87171", "#60a5fa"), ("hoy", "#ef4444", "#3b82f6"), ("futuro", "#fb923c", "#38bdf8")]:
        sub = df[df["tipo"] == tipo]
        if sub.empty: continue
        
        fig.add_trace(go.Scatter(
            x=sub["label"], y=sub["max"], mode="markers+text",
            text=sub["max"].apply(lambda v: f"{v:.0f}{unit}"),
            textposition="top center", textfont=dict(color=c_max, size=12, weight="bold"),
            marker=dict(color=c_max, size=7), hoverinfo="skip", showlegend=False,
        ))
        fig.add_trace(go.Scatter(
            x=sub["label"], y=sub["min"], mode="markers+text",
            text=sub["min"].apply(lambda v: f"{v:.0f}{unit}"),
            textposition="bottom center", textfont=dict(color=c_min, size=12, weight="bold"),
            marker=dict(color=c_min, size=7), hoverinfo="skip", showlegend=False,
        ))

    # Ajustar el rango Y con un pequeño margen para que no se corten los textos
    rango_min = df["min"].min() - (df["max"].max() - df["min"].min())*0.15
    rango_max = df["max"].max() + (df["max"].max() - df["min"].min())*0.15
    if rango_min == rango_max: rango_min -= 1; rango_max += 1

    fig.update_layout(
        margin=dict(l=0, r=0, t=30, b=0),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color=fg, family="Source Sans 3"),
        xaxis=dict(showgrid=False, tickfont=dict(size=12)),
        yaxis=dict(showgrid=True, gridcolor=grid_color, zeroline=False, range=[rango_min, rango_max]),
        barmode="overlay",
    )
    return fig

def tarjetas_noticiero(df: pd.DataFrame) -> html.Div:
    """Genera el clásico cuadro de pronóstico de la TV."""
    if df.empty:
        return html.Div()

    tarjetas = []
    for _, row in df.iterrows():
        # Determinar ícono del clima
        icono = "☀️"
        cielo = str(row.get("cielo", "")).lower()
        if "lluvia" in cielo: icono = "🌧️"
        elif "nublado" in cielo and "parcial" not in cielo: icono = "☁️"
        elif "parcial" in cielo: icono = "⛅"

        # Color de fondo según el tipo
        clase_tipo = f"is-{row['tipo']}"

        # Si es Aire, mostramos números sin el símbolo de grado
        es_aire = row.get("es_aire", False)
        fmt = "{:.0f}" if es_aire else "{:.0f}°"

        tarjetas.append(
            html.Div([
                html.Div(row["label"].upper(), className="nc-dia"),
                html.Div(icono, className="nc-icono"),
                html.Div(fmt.format(row["max"]), className="nc-max"),
                html.Div(fmt.format(row["min"]), className="nc-min"),
            ], className=f"noticiero-card {clase_tipo}")
        )

    return html.Div(tarjetas, className="noticiero-grid")
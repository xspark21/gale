from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
from dash import html
from plotly.subplots import make_subplots

from src.datos.geo import normalizar
from src.dominio.aqi import POLLUTANTS
from src.dominio.stats import summarize
from src.ui import tema
from src.ui.tema import FUENTE

GRAPH_CONFIG = {"displayModeBar": False, "responsive": True}
DE_24H = {"pm25": ", 24 h", "pm10": ", 24 h"}
ETIQUETAS_DROPDOWN = {"search": "Buscar", "clear_search": "Borrar búsqueda", "clear_selection": "Quitar selección",
                      "no_options_found": "Sin resultados"}


def num(v: float, d: int = 1) -> str:
    if v is None or v != v:
        return "\u2013"
    return f"{v:.{d}f}".replace("-", "\u2212")

def vacio(texto: str, error: bool = False) -> html.P:
    return html.P(texto, className="empty is-error" if error else "empty")


def _fila(celdas: list, **kwargs) -> html.Tr:
    return html.Tr([html.Td(c, className="num" if i else "") for i, c in enumerate(celdas)], **kwargs)


def _tabla(header: list, filas: list[html.Tr], foot: list[list] | None, cls: str = "") -> html.Div:
    head = html.Thead(html.Tr([html.Th(h, className="num" if i else "") for i, h in enumerate(header)]))
    partes = [head, html.Tbody(filas)]
    if foot:
        partes.append(html.Tfoot([_fila(f) for f in foot]))
    return html.Div(html.Table(partes, className=f"data {cls}".strip()), className="table-wrap")


def table(header: list, rows: list[list], foot: list[list] | None = None, cls: str = "") -> html.Div:
    return _tabla(header, [_fila(r) for r in rows], foot, cls)


def label_unit(name: str, unit: str) -> list:
    return [name, html.Span(f" {unit}", className="unit")]

def aire_stats(series: pd.DataFrame, alert_aqi: int) -> html.Div:
    header = [
        "Indicador", "Actual", "Guía OMS", "% de la guía",
        "Mín.", "Máx.", "Media", "Mediana", "P95", "Horas sobre guía",
    ]
    series = {c: series[c].loc[:series[c].last_valid_index()] for c in ("aqi", *POLLUTANTS)}  # cada uno hasta su última medición
    s = summarize(series["aqi"])
    over = int((series["aqi"].iloc[-24:] > alert_aqi).sum())
    rows = [[label_unit("ICA", "EPA, MP2,5 de 24 h"), num(s["actual"], 0), "\u2014", "\u2014", num(s["min"], 0), num(s["max"], 0),
             num(s["mean"], 0), num(s["median"], 0), num(s["p95"], 0), str(over)]]
    for key, (name, guide, unit, d) in POLLUTANTS.items():
        if series[key].isna().all():
            continue
        s = summarize(series[key])
        pct = s["actual"] / guide * 100
        over = int((series[key].iloc[-24:] > guide).sum())
        rows.append([
            label_unit(name, f"{unit}{DE_24H.get(key, '')}"), num(s["actual"], d), num(guide, 0 if guide >= 10 else 1),
            html.Span(f"{pct:.0f} %", className="over" if pct > 100 else ""),
            num(s["min"], d), num(s["max"], d), num(s["mean"], d), num(s["median"], d), num(s["p95"], d), str(over),
        ])
    return table(header, rows)

def _base(fig: go.Figure, T: dict, margin: dict) -> go.Figure:
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", autosize=True, showlegend=False,
        font={"family": FUENTE, "color": T["fg"], "size": 11}, margin=margin,
        hoverlabel={"bgcolor": T["bg"], "bordercolor": T["line"],
                    "font": {"family": FUENTE, "color": T["fg"], "size": 12}},
        uirevision="keep",
    )
    return fig

def _axes(fig: go.Figure, T: dict) -> None:
    fig.update_xaxes(gridcolor=T["line"], zeroline=False, linecolor=T["line"],
                     tickformat="%H:%M\n%d/%m", hoverformat="%d/%m %H:%M",
                     tickfont={"size": 10, "color": T["muted"]})
    fig.update_yaxes(gridcolor=T["line"], zeroline=False, showline=False, nticks=3,
                     tickfont={"size": 10, "color": T["muted"]})


def _rows_figure(n: int, T: dict, x_shared: bool = True) -> go.Figure:
    return make_subplots(rows=n, cols=1, shared_xaxes=x_shared, vertical_spacing=0.075)


def _row_title(fig: go.Figure, i: int, text: str, T: dict) -> None:
    axis = fig.layout["yaxis" if i == 1 else f"yaxis{i}"]
    fig.add_annotation(xref="paper", yref="paper", x=0, y=axis.domain[1], text=text, showarrow=False,
                       xanchor="left", yanchor="bottom", font={"size": 11, "color": T["muted"]})


def aire_series(df: pd.DataFrame, station: str, theme: str) -> go.Figure:
    T = tema.paleta(theme)
    st = df[df["estacion"] == station]
    spec = [("aqi", "ICA (EPA, MP2,5 de 24 h)", [50, 100])] + [
        (k, f"{n} ({u}{DE_24H.get(k, '')})", [g]) for k, (n, g, u, _) in POLLUTANTS.items()
        if st[k].notna().any()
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
    return _base(fig, T, {"l": 38, "r": 10, "t": 20, "b": 34})


def pronostico_figura(horas: pd.DataFrame, ahora: pd.Timestamp, theme: str) -> go.Figure:
    T = tema.paleta(theme)
    fig = _rows_figure(2, T)
    fig.add_scatter(x=horas["hora"], y=horas["T"], mode="lines", line={"color": T["accent"], "width": 1.8},
                    row=1, col=1, hovertemplate="%{y:.1f} °C<extra></extra>")
    fig.add_bar(x=horas["hora"], y=horas["prob_lluvia"], customdata=horas["precip"], marker_color=T["accent"],
                opacity=0.55, row=2, col=1, hovertemplate="%{y:.0f} % · %{customdata:.1f} mm<extra>Lluvia</extra>")
    fig.update_yaxes(range=[0, 100], row=2, col=1)
    for i in (1, 2):
        fig.add_vline(x=ahora, line_dash="dot", line_width=1, line_color=T["muted"], row=i, col=1)
    _row_title(fig, 1, "Temperatura (°C)", T)
    _row_title(fig, 2, "Probabilidad de lluvia (%)", T)
    _axes(fig, T)
    fig.update_layout(hovermode="x unified")
    return _base(fig, T, {"l": 38, "r": 10, "t": 20, "b": 34})


def opciones_comuna(items: list[dict]) -> list[dict]:
    return [{"label": html.Span([html.Span(o["comuna"], className="op-comuna"), html.Span(o["region"], className="op-region")],
                                className="op"),
             "value": o["comuna"], "search": f"{o['comuna']} {normalizar(o['comuna'])}"}
            for o in items]

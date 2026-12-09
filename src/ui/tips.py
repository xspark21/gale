"""Tarjetas de información al pasar el mouse (estilo LoL).

Cada tarjeta trae dos niveles en el mismo HTML:
  * `.brief`: resumen legible.
  * `.tech`: valores exactos, estadísticos y trazabilidad del cálculo (se ve con Shift o con el botón de detalle).
El cambio entre niveles lo hace solo CSS (ver assets/css/tips.css y assets/js/tips.js), sin pasar por el servidor.

Solo se muestran datos y los cálculos que el propio tablero hace; no hay interpretaciones.
Las tarjetas viven ocultas en `#tip-bank`; el JS clona la que corresponda a `data-tip="<clave>"`.
Claves: `st:aire:<estación>`, `st:clima:<estación>`, `kpi:<nombre>`.
"""
from __future__ import annotations

from functools import lru_cache

import pandas as pd
from dash import html

from src.datos.series import (
    ALERT_AQI,
    CLIMA_ROWS,
    ENT,
    ENTS,
    IDW_POWER,
    REAL,
    RAIN_DECAY,
    RAIN_REF_MM,
    WIND_DECAY,
    WIND_REF_KMH,
    current_data,
    data_key,
    latest_rows,
    rain_24h,
)
from src.boletin.gec import condiciones_24h
from src.dominio.aqi import AQI_LEVELS, POLLUTANTS, aqi_category, pm25_breakpoint
from src.dominio.stats import summarize
from src.ui.components import num, signed

STAT_KEYS = ["aqi", "pm25", "pm10", "o3", "no2", "so2", "co", "temp", "humedad", "rocio", "viento", "presion", "precip"]
PAGE_NAME = {"aire": "Aire", "clima": "Clima"}


# ---------------------------------------------------------------------------
# Piezas
# ---------------------------------------------------------------------------
def _tip(key: str, children: list) -> html.Div:
    return html.Div(children, className="tip", **{"data-tip": key})


def _head(name: str, sub, big, big_label: str) -> html.Div:
    return html.Div([
        html.Div([html.Div(name, className="tip-name"), html.Div(sub, className="tip-sub")]),
        html.Div([html.Span(big, className="tip-big"), html.Span(big_label, className="tip-big-label")],
                 className="tip-bigbox"),
    ], className="tip-head")


def _foot(brief_text: str) -> html.Div:
    return html.Div([
        html.Span([brief_text, " · Mantén ", html.Kbd("Shift"), " para el detalle técnico"], className="brief"),
        html.Span([brief_text, " · Suelta ", html.Kbd("Shift"), " para volver al resumen"], className="tech"),
    ], className="tip-foot")


def _row(label: str, value: str, unit: str = "", extra=None) -> html.Div:
    return html.Div([
        html.Span(label, className="tip-k"),
        html.Span([html.Span(value, className="tip-v"), html.Span(f" {unit}" if unit else "", className="unit")],
                  className="tip-val"),
        html.Span(extra, className="tip-x"),
    ], className="tip-row")


def _bar(pct: float, label: str) -> list:
    return [html.Span(html.I(style={"width": f"{min(pct, 100):.1f}%"}), className="tip-bar"),
            html.Span(label, className="tip-pct over" if pct > 100 else "tip-pct")]


def _table(header: list[str], rows: list[list]) -> html.Div:
    head = html.Thead(html.Tr([html.Th(h, className="" if i == 0 else "num") for i, h in enumerate(header)]))
    body = html.Tbody([html.Tr([html.Td(c, className="" if i == 0 else "num") for i, c in enumerate(r)])
                       for r in rows])
    return html.Div(html.Table([head, body], className="tip-table"), className="tech")


def _meta(items: list[tuple[str, str]]) -> html.Div:
    out = []
    for k, v in items:
        out += [html.Dt(k), html.Dd(v)]
    return html.Div(html.Dl(out, className="tip-meta"), className="tech")


def _aqi_scale(aqi: float) -> html.Div:
    segs, labels, prev = [], [], 0
    for limit, _label, _ in AQI_LEVELS:
        active = prev < aqi <= limit or (prev == 0 and aqi <= limit)
        segs.append(html.I(className="on" if active else "", style={"flex": limit - prev}))
        labels.append(html.Span(str(limit), style={"flex": limit - prev}))
        prev = limit
    return html.Div([html.Div(segs, className="tip-scale"), html.Div(labels, className="tip-scale-labels tech")],
                    className="tip-scale-wrap")


# ---------------------------------------------------------------------------
# Estaciones
# ---------------------------------------------------------------------------
def _source_label(row) -> str:
    if row["has_station"]:
        return "Con estación"
    return f"Modelada por IDW · {row['nearest_km']:.0f} km de {row['nearest_station']}"


def _origin_aire(row) -> str:
    if REAL:
        return "SINCA (Ministerio del Medio Ambiente), dato preliminar sin validar"
    if row["has_station"]:
        return f"datos_simulados.csv, columna {row['sim_col']} × {num(row['escala'], 4)}"
    return (f"IDW (potencia {IDW_POWER}) desde las estaciones de la región; la más cercana es {row['nearest_station']} "
            f"({num(row['nearest_km'], 1)} km). PM2.5 × (1 − {WIND_DECAY}·min(viento/{WIND_REF_KMH:g}, 1)) "
            f"× (1 − {RAIN_DECAY}·min(lluvia/{RAIN_REF_MM:g}, 1))")


def _over_hours(series: pd.DataFrame, key: str, limit: float) -> int:
    return int((series[key].iloc[-24:] > limit).sum())


def aire_tip(name: str, series: pd.DataFrame, st: dict) -> html.Div:
    row = series.iloc[-1]
    cat = aqi_category(row["aqi"])
    sub = [row["region"], f" · {_source_label(row)}",
           html.Span(f" · {num(row['lat'], 6)}, {num(row['lon'], 6)}", className="tech")]

    rows = []
    for key in ("pm25", "pm10", "o3", "no2"):
        label, guide, unit, d = POLLUTANTS[key]
        pct = row[key] / guide * 100
        rows.append(_row(label, num(row[key], d), unit, _bar(pct, f"{pct:.0f} %")))
    brief = html.Div([
        html.Div("Concentración · % de la guía OMS 24 h", className="tip-sec"),
        *rows,
        html.Div(f"Temp. {num(row['temp'])} °C · Hum. {num(row['humedad'], 0)} % · Viento {num(row['viento'], 0)} km/h",
                 className="tip-line"),
    ], className="brief")

    t_rows = [["ICA", num(row["aqi"], 0), signed(st["aqi"]["delta"], 0), num(st["aqi"]["min"], 0),
               num(st["aqi"]["max"], 0), num(st["aqi"]["mean"], 2),
               num(st["aqi"]["p95"], 2), "—", "—", str(_over_hours(series, "aqi", ALERT_AQI))]]
    for key, (label, guide, unit, d) in POLLUTANTS.items():
        s = st[key]
        t_rows.append([f"{label} ({unit})", num(s["actual"], d + 3), signed(s["delta"], d + 3), num(s["min"], d + 3),
                       num(s["max"], d + 3), num(s["mean"], d + 3), num(s["p95"], d + 3),
                       num(guide, 0 if guide >= 10 else 1), f"{s['actual'] / guide * 100:.2f} %",
                       str(_over_hours(series, key, guide))])
    pm_r, (c_lo, c_hi, i_lo, i_hi) = pm25_breakpoint(row["pm25"])
    meta = _meta([
        ("Medición", f"{row['timestamp']:%Y-%m-%d %H:%M}"),
        ("Cálculo del ICA", f"f(PM2.5 = {num(pm_r, 1)}) · tramo EPA {c_lo}–{c_hi} µg/m³ → {i_lo}–{i_hi}"),
        ("PM2.5 / PM10", num(row["pm25"] / row["pm10"], 4)),
        ("Origen" if REAL else "Origen (simulado)", _origin_aire(row)),
        ("Ventana de estadísticos", "últimas 24 h (Δ: respecto de 1 h antes; P95: percentil 95)"),
    ])
    tech = html.Div([
        html.Div("Estadísticos exactos de 24 h", className="tip-sec"),
        _table(["Variable", "Actual", "Δ 1 h", "Mín.", "Máx.", "Media", "P95", "Guía", "% guía", "h > guía"],
               t_rows),
        meta,
    ], className="tech")
    return _tip(f"st:aire:{name}", [
        _head(name, sub, num(row["aqi"], 0), cat["label"]),
        _aqi_scale(row["aqi"]), brief, tech, _foot("Clic: seleccionar"),
    ])


def clima_tip(name: str, series: pd.DataFrame, st: dict, rain: float) -> html.Div:
    row = series.iloc[-1]
    wet = int((series["precip"].iloc[-24:] > 0).sum())
    sub = [row["region"], html.Span(f" · {num(row['lat'], 6)}, {num(row['lon'], 6)}", className="tech")]

    def line(key, label, unit, d):
        return _row(label, num(row[key], d), unit, f"Δ 1 h {signed(st[key]['delta'], d)}")

    # --- Resumen (visible por defecto) ---
    brief = html.Div([
        html.Div(f"Variación en 1 h: {signed(st['temp']['delta'])} °C", className="tip-sec"),
        line("humedad", "Humedad relativa", "%", 0),
        line("viento", "Viento", "km/h", 0),
        line("presion", "Presión", "hPa", 1),
        line("rocio", "Punto de rocío", "°C", 1),
        _row("Lluvia en 24 h", num(rain, 1), "mm", f"{wet} h con lluvia"),
    ], className="brief")

    # --- Detalle técnico (Shift): mismo formato reducido que clima_stats ---
    t_rows = []
    for key, label, unit, d in CLIMA_ROWS:
        if key == "precip":
            continue  # precipitación va aparte
        s = st[key]
        # Presión: Δ 3 h (mejor indicador de tormenta que 1 h)
        if key == "presion" and len(series) >= 4:
            delta = float(series["presion"].iloc[-1] - series["presion"].iloc[-4])
        else:
            delta = s["delta"]
        t_rows.append([
            f"{label} ({unit})",
            num(s["actual"], d + 3),
            signed(delta, d + 3),
            num(s["min"], d + 3),
            num(s["max"], d + 3),
            num(s["mean"], d + 3),
            signed(s["slope"], d + 3),
        ])

    last24 = series["precip"].iloc[-24:]
    acum = float(last24.sum())
    horas_lluvia = int((last24 > 0).sum())
    imax = float(last24.max())
    t_rows.append([
        "Precipitación (mm)",
        f"{acum:.1f}",
        "—",
        f"{horas_lluvia} h",
        f"{imax:.1f} mm/h",
        "—",
        "—",
    ])

    meta = _meta([
        ("Medición", f"{row['timestamp']:%Y-%m-%d %H:%M}"),
        ("Lluvia acumulada 24 h", f"{num(rain, 4)} mm en {wet} h con lluvia"),
        ("Punto de rocío", "Magnus (a = 17.62, b = 243.12) a partir de temperatura y humedad"),
        *([("Origen", "Open-Meteo (modelo) en la ubicación de la estación; no es un sensor de la estación")] if REAL else [
            ("Ajuste por latitud", f"{signed(row['lat_offset'], 4)} °C sobre la serie base de temperatura"),
            ("Origen simulado", "series T, RH, ws y precip de datos_simulados.csv (últimas 48 h)"),
        ]),
        ("Δ presión", "3 h (mejor indicador de tormenta que 1 h)"),
        ("Ventana de estadísticos", "últimas 24 h (Tend. 6 h: pendiente por hora de una recta ajustada a 6 h)"),
    ])

    tech = html.Div([
        html.Div("Estadísticos exactos de 24 h", className="tip-sec"),
        _table(["Variable", "Actual", "Δ", "Mín.", "Máx.", "Media", "Tend. 6 h*"], t_rows),
        html.P(
            "Tend. 6 h* es la pendiente de las últimas 6 h; en ciclos diarios refleja "
            "el sol, no una anomalía. No es una predicción.",
            className="tip-line",
        ),
        meta,
    ], className="tech")

    return _tip(f"st:clima:{name}", [
        _head(name, sub, f"{num(row['temp'], 1)} °C", "Temperatura"),
        brief, tech, _foot("Clic: seleccionar"),
    ])

# ---------------------------------------------------------------------------
# Indicadores del inicio
# ---------------------------------------------------------------------------
def _kpi_tip(key: str, title: str, values: pd.Series, unit: str, d: int, definition: str, page: str,
             big: str, over: float | None = None) -> html.Div:
    ordered = values.sort_values(ascending=False)
    top = ordered.head(3)
    brief = html.Div([
        html.Div("Mayores valores", className="tip-sec"),
        *[_row(n, num(v, d), unit) for n, v in top.items()],
        html.Div(definition, className="tip-line"),
    ], className="brief")
    st = html.Div([
        html.Div("Resumen entre estaciones", className="tip-sec"),
        _meta([(ENTS, str(len(values))), ("Media", f"{num(values.mean(), d + 3)} {unit}"),
               ("Desv. est.", f"{num(values.std(ddof=1), d + 3)} {unit}"),
               ("Mínimo", f"{num(values.min(), d + 3)} {unit} · {values.idxmin()}"),
               ("Máximo", f"{num(values.max(), d + 3)} {unit} · {values.idxmax()}"),
               ("Definición", definition)]),
        html.Div(f"Todas las {ENTS.lower()}, de mayor a menor ({unit})", className="tip-sec"),
        html.Div([html.Div([html.Span(n), html.Span(num(v, d + 3), className="over" if over is not None and v > over else "")],
                           className="tip-li") for n, v in ordered.items()], className="tip-cols"),
    ], className="tech")
    return _tip(f"kpi:{key}", [
        _head(title, f"{ENTS} de la región", big, ""), brief, st, _foot(f"Clic: abrir {PAGE_NAME[page]}"),
    ])


def kpi_tips(latest: pd.DataFrame, rain: pd.Series, gec: pd.DataFrame) -> list[html.Div]:
    ts = f"{latest['timestamp'].max():%d-%m %H:%M}"
    base = f"Promedio simple de las {ENTS.lower()} en la última medición ({ts})"
    idx = latest.set_index("estacion")
    en_alerta = gec[gec["nivel"] >= 2]   # Alerta GEC o peor: mismo criterio que la tarjeta de Inicio y las tablas de Aire
    return [
        _kpi_tip("temp", "Temperatura media", idx["temp"], "°C", 1, base, "clima", f"{idx['temp'].mean():.1f} °C"),
        _kpi_tip("humedad", "Humedad media", idx["humedad"], "%", 0, base, "clima", f"{idx['humedad'].mean():.0f} %"),
        _kpi_tip("lluvia", "Lluvia en 24 h", rain, "mm", 1, f"Promedio de la lluvia acumulada en 24 h por {ENT.lower()}",
                 "clima", f"{rain.mean():.1f} mm"),
        _kpi_tip("aqi", "ICA medio", idx["aqi"].astype(float), "", 0, base, "aire", f"{idx['aqi'].mean():.0f}"),
        _kpi_tip("alertas", f"{ENTS} en alerta", gec["pm25"], "µg/m³ MP2,5 24 h", 0,
                 f"{ENTS} en Alerta GEC o peor (promedio 24 h de MP2,5 y MP10; manda el peor de los dos): "
                 f"{', '.join(en_alerta.index[:6]) or 'ninguna'}", "aire",
                 f"{len(en_alerta)} de {len(gec)}"),
    ]


# ---------------------------------------------------------------------------
# Banco completo
# ---------------------------------------------------------------------------
def build_bank(region: str) -> list[html.Div]:
    """Banco de tarjetas de la región; se arma una vez por hora (los datos solo cambian al cambiar la hora)."""
    return _bank(region, data_key())


@lru_cache(maxsize=4)
def _bank(region: str, _key: str) -> list[html.Div]:
    df = current_data(region)
    latest = latest_rows(df)
    rain = rain_24h(df)
    gec = condiciones_24h(df)
    tips: list[html.Div] = []
    for name, series in df.groupby("estacion", sort=False):
        st = {k: summarize(series[k]) for k in STAT_KEYS}
        tips.append(aire_tip(name, series, st))
        tips.append(clima_tip(name, series, st, float(rain[name])))
    return tips + kpi_tips(latest, rain, gec)

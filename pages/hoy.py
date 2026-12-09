"""Hoy: pronóstico GEC y recomendaciones por región (vista pública)."""
from __future__ import annotations

import math

import dash
from dash import Input, Output, callback, clientside_callback, dcc, html

from src.boletin.gec import condiciones_24h
from src.boletin.prototipo import clasificar, construir_vista, hoy_local, parse_estado
from src.datos.series import (
    DEFAULT_REGION,
    REAL,
    current_data,
    default_station_for,
    latest_rows,
    rain_24h,
)
from src.ui.choropleth import choropleth_figure
from src.ui.components import panel
from src.ui.mascota import comp_mascota_reactiva

dash.register_page(
    __name__, path="/hoy", name="Hoy",
    title="Red de monitoreo · Hoy", order=1,
)


# ---------------------------------------------------------------------------
# Puente current_data(region) → contrato "estado" de prototipo
# ---------------------------------------------------------------------------
def _cielo_estimado(humedad: float, lluvia_mm: float) -> str:
    if lluvia_mm >= 1.0:
        return "Lluvia"
    if humedad >= 75:
        return "Nublado"
    if humedad >= 55:
        return "Parcialmente nublado"
    return "Despejado"

def _comunas_limpias(region: str) -> list[str]:
    df = current_data(region)
    if df is None or df.empty:
        return []
    latest = latest_rows(df)
    if latest.empty:
        return []
    return latest.nsmallest(3, "pm25")["estacion"].tolist()

def _ventilacion_por_viento(v_ms: float) -> str:
    if v_ms >= 3.5:
        return "Buena"
    if v_ms >= 1.5:
        return "Regular"
    return "Mala"


def _safe_float(v, default: float = 0.0) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    return default if math.isnan(f) or math.isinf(f) else f


def estado_desde_region(region: str, station: str | None = None) -> dict:
    """Convierte current_data(region) en el dict que consume construir_vista."""
    df = current_data(region)
    if df is None or df.empty:
        raise ValueError(f"Sin datos para {region}.")

    station = station or default_station_for(region)
    series = df[df["estacion"] == station].sort_values("timestamp")
    if series.empty:
        station = default_station_for(region)
        series = df[df["estacion"] == station].sort_values("timestamp")
    if series.empty:
        raise ValueError(f"Sin mediciones de estación en {region}.")

    gec = condiciones_24h(df)
    row = series.iloc[-1]
    g = gec.loc[station] if station in gec.index else None

    ventana = series.tail(24)
    tmin = _safe_float(ventana["temp"].min())
    tmax = _safe_float(ventana["temp"].max())
    viento_ms = _safe_float(row["viento"]) / 3.6
    humedad = _safe_float(row["humedad"])

    rain_series = rain_24h(df)
    lluvia_mm = _safe_float(rain_series.get(station, 0.0) if hasattr(rain_series, "get") else 0.0)
    wet_h = int((ventana["precip"] > 0).sum())
    prob_lluvia = 80.0 if (lluvia_mm >= 1.0 or wet_h >= 2) else 0.0

    pm10 = _safe_float(g["pm10"] if g is not None else row["pm10"])
    pm25 = _safe_float(g["pm25"] if g is not None else row["pm25"])
    pm10 = max(pm10, pm25)

    return {
        "fuente": f"{'SINCA' if REAL else 'Serie simulada'} · {station} · {region}",
        "actualizado": row["timestamp"].isoformat() if hasattr(row["timestamp"], "isoformat") else str(row["timestamp"]),
        "dias": [{
            "fecha": hoy_local().isoformat(),
            "pm10": pm10,
            "pm25": pm25,
            "cielo": _cielo_estimado(humedad, lluvia_mm),
            "tmin": max(-30.0, min(50.0, tmin)),
            "tmax": max(-30.0, min(50.0, tmax)),
            "viento": max(0.0, min(40.0, viento_ms)),
            "dir": "SO",
            "hum": max(0.0, min(100.0, humedad)),
            "lluvia": prob_lluvia,
            "vent": _ventilacion_por_viento(viento_ms),
            "inversion": False,
        }],
    }


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------
layout = html.Div(
    id="hoy-root",
    className="bl us-page",
    **{"data-theme": "light"},
    children=[
        html.Header([
            html.Div([
                html.P(id="hoy-page-kicker", children="Hoy", className="bl-kicker"),
                html.H1("Calidad del aire", className="bl-brand"),
            ]),
            html.Div(id="hoy-page-mascot"),
        ], className="bl-top"),
        html.Div(id="hoy-page-vigencia"),
        html.Main([
            html.Div(id="hoy-page-vista"),
        ]),
    ],
)


clientside_callback(
    """
    function(currentTheme) {
        const t = (currentTheme === 'dark' || currentTheme === 'light') ? currentTheme : 'light';
        document.documentElement.setAttribute('data-theme', t);
        return t;
    }
    """,
    Output("hoy-root", "data-theme", allow_duplicate=True),
    Input("theme", "data"),
    prevent_initial_call="initial_duplicate",
)


@callback(
    Output("hoy-page-kicker", "children"),
    Input("region-select", "value"),
    Input("meta-stamp", "data"),
)
def _kicker(region, stamp):
    region = region or DEFAULT_REGION
    base = f"Hoy · {region}"
    return f"{base} · {stamp}" if stamp else base


@callback(
    Output("hoy-page-vigencia", "children"),
    Output("hoy-page-vista", "children"),
    Output("hoy-page-mascot", "children"),
    Input("data-key", "data"),
    Input("region-select", "value"),
    Input("station", "data"),
    Input("modo", "data"),
    Input("theme", "data"),
)
def update_hoy(_, region, station, modo, theme):
    import dash
    from dash import dcc
    
    region = region or DEFAULT_REGION
    try:
        estado = estado_desde_region(region, station)
    except ValueError as e:
        return (
            "", 
            html.Div(str(e), className="bl-loading"),
            comp_mascota_reactiva("Regular", frase_personalizada=f"Sin datos para {region}."),
        )

    # Generar el mapa y envolverlo en panel
    df = current_data(region)
    if df is not None and not df.empty:
        gec = condiciones_24h(df)
        latest = latest_rows(df)
        est_sel = station or default_station_for(region)
        fig = choropleth_figure(
            latest, theme or "light",
            est_sel, {"station": est_sel},
            region, gec,
        )
        mapa = panel(
            "Mapa de estaciones por comuna",
            html.Div(
                dcc.Graph(figure=fig, config={"displayModeBar": False}, style={"height": "450px"}),
                className="bl-embed",
            ),
            sub="Color: condición GEC (promedio 24 h)",
            cls="grow",
        )
    else:
        mapa = None

    modo_activo = modo if modo in ("usual", "tecnico") else "usual"
    vig, _dias, cuerpo = construir_vista(
        estado, 0, "general",
        modo=modo_activo,
        incluir_mapa=False,
        comunas_limpias=_comunas_limpias(region),
        mapa_personalizado=mapa,    # El mapa se inyecta aquí dentro
    )

    try:
        est = parse_estado(estado, hoy_local())
        _, _, pron = est.dias[0]
        cond = clasificar(pron.pm10, pron.pm25).condicion
        mascot = comp_mascota_reactiva(
            condicion=cond,
            prob_lluvia=pron.meteo.pron_lluvia if hasattr(pron.meteo, "pron_lluvia") else pron.meteo.prob_lluvia,
            humedad=pron.meteo.humedad,
            viento_ms=pron.meteo.viento_ms,
        )
    except Exception:
        mascot = comp_mascota_reactiva("Bueno")

    # Retornamos SOLO los 3 elementos que pide el Output (el mapa ya va dentro de 'cuerpo')
    return vig, cuerpo, mascot
    import dash
    from dash import dcc
    
    region = region or DEFAULT_REGION
    try:
        estado = estado_desde_region(region, station)
    except ValueError as e:
        return (
            "", html.Div(str(e), className="bl-loading"),
            comp_mascota_reactiva("Regular", frase_personalizada=f"Sin datos para {region}."),
        )

    modo_activo = modo if modo in ("usual", "tecnico") else "usual"
    vig, _dias, cuerpo = construir_vista(
        estado, 0, "general",
        modo=modo_activo,
        incluir_mapa=False,
        comunas_limpias=_comunas_limpias(region),
    )

    # Generar mapa real y envolverlo en panel
    df = current_data(region)
    if df is not None and not df.empty:
        gec = condiciones_24h(df)
        latest = latest_rows(df)
        est_sel = station or default_station_for(region)
        fig = choropleth_figure(
            latest, theme or "light",
            est_sel, {"station": est_sel},
            region, gec,
        )
        mapa = panel(
            "Mapa de estaciones por comuna",
            html.Div(
                dcc.Graph(figure=fig, config={"displayModeBar": False}, style={"height": "450px"}),
                className="bl-embed",
            ),
            sub="Color: condición GEC (promedio 24 h)",
            cls="grow",
        )
    else:
        mapa = None

    modo_activo = modo if modo in ("usual", "tecnico") else "usual"
    vig, _dias, cuerpo = construir_vista(
        estado, 0, "general",
        modo=modo_activo,
        incluir_mapa=False,
        comunas_limpias=_comunas_limpias(region),
        mapa_personalizado=mapa,       # ← Se lo pasamos aquí
    )
    
    region = region or DEFAULT_REGION
    try:
        estado = estado_desde_region(region, station)
    except ValueError as e:
        return (
            "", html.Div(str(e), className="bl-loading"),
            comp_mascota_reactiva("Regular", frase_personalizada=f"Sin datos para {region}."),
            "",
        )

    modo_activo = modo if modo in ("usual", "tecnico") else "usual"
    vig, _dias, cuerpo = construir_vista(
        estado, 0, "general",
        modo=modo_activo,
        incluir_mapa=False,
        comunas_limpias=_comunas_limpias(region),
    )

    # Mapa real envuelto en dcc.Graph
    df = current_data(region)
    if df is None or df.empty:
        mapa = ""
    else:
        gec = condiciones_24h(df)
        latest = latest_rows(df)
        est_sel = station or default_station_for(region)
        
        fig = choropleth_figure(
            latest, theme or "light",
            est_sel, {"station": est_sel},
            region, gec,
        )
        mapa = dcc.Graph(figure=fig, config={"displayModeBar": False}, style={"height": "500px"})

    try:
        est = parse_estado(estado, hoy_local())
        _, _, pron = est.dias[0]
        cond = clasificar(pron.pm10, pron.pm25).condicion
        mascot = comp_mascota_reactiva(
            condicion=cond,
            prob_lluvia=pron.meteo.prob_lluvia,
            humedad=pron.meteo.humedad,
            viento_ms=pron.meteo.viento_ms,
        )
    except Exception:
        mascot = comp_mascota_reactiva("Bueno")

    return vig, cuerpo, mascot, mapa
    region = region or DEFAULT_REGION
    try:
        estado = estado_desde_region(region, station)
    except ValueError as e:
        return (
            "",
            html.Div(str(e), className="bl-loading"),
            comp_mascota_reactiva(
                condicion="Regular",
                frase_personalizada=f"Sin datos para {region}.",
            ),
            "",
        )

    modo_activo = modo if modo in ("usual", "tecnico") else "usual"
    vig, _dias, cuerpo = construir_vista(
        estado, 0, "general", modo=modo_activo, incluir_mapa=False,comunas_limpias=_comunas_limpias(region), 
    )

    # Mapa real de la región (mismo que /aire)
    mapa = ""
    try:
        df = current_data(region)
        if df is not None and not df.empty:
            gec = condiciones_24h(df)
            latest = latest_rows(df)
            mapa = html.Div(
                html.Details(
                    [
                        html.Summary("Mapa de estaciones por comuna"),
                        html.Div(
                            choropleth_figure(
                                latest, theme or "light",
                                station=None, focus=None,
                                region=region, gec=gec,
                            ),
                            className="bl-embed",
                        ),
                    ],
                    className="us-disclosure",
                ),
            )
    except Exception:
        mapa = ""

    try:
        est = parse_estado(estado, hoy_local())
        _, _, pron = est.dias[0]
        cond = clasificar(pron.pm10, pron.pm25).condicion
        mascot = comp_mascota_reactiva(
            condicion=cond,
            prob_lluvia=pron.meteo.prob_lluvia,
            humedad=pron.meteo.humedad,
            viento_ms=pron.meteo.viento_ms,
        )
    except Exception:
        mascot = comp_mascota_reactiva("Bueno")

    return vig, cuerpo, mascot, mapa
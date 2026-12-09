"""Hoy: pronóstico GEC y recomendaciones por región (vista pública)."""
from __future__ import annotations

import math

import dash
import plotly.graph_objects as go
from dash import Input, Output, callback, dcc, html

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
            # Envolvemos el mapa en el panel para recuperar el botón de maximizar
            html.Div(
                id="hoy-page-mapa-container",
                children=[
                    panel(
                        "Mapa de estaciones por comuna",
                        dcc.Loading(
                            dcc.Graph(
                                id="hoy-page-mapa",
                                config={"displayModeBar": False, "responsive": True},
                                style={"height": "450px", "width": "100%"}
                            ),
                            type="circle",
                        ),
                        sub="Color: condición GEC (promedio 24 h)",
                        cls="grow"
                    )
                ],
                style={"marginTop": "20px"}
            )
        ]),
    ],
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
    Output("hoy-page-mapa", "figure"),    # <-- Ahora actualiza la figura del mapa
    Input("data-key", "data"),
    Input("region-select", "value"),
    Input("station", "data"),
    Input("modo", "data"),
    Input("theme", "data"),
)
def update_hoy(_, region, station, modo, theme):
    try:
        region = region or DEFAULT_REGION
        estado = estado_desde_region(region, station)
        
        # 1. Generar solo la figura de Plotly
        fig = go.Figure() # Gráfico vacío por si falla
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
            # Forzar autosize para que llene el contenedor
            fig.update_layout(autosize=True, margin={"r":0,"t":0,"l":0,"b":0})

        # 2. Construir la vista de texto (sin inyectarle el mapa)
        modo_activo = modo if modo in ("usual", "tecnico") else "usual"
        vig, _dias, cuerpo = construir_vista(
            estado, 0, "general",
            modo=modo_activo,
            incluir_mapa=False,
            comunas_limpias=_comunas_limpias(region),
            mapa_personalizado=None, # <-- Ya no inyectamos el mapa aquí
        )

        # 3. Mascota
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

        # Devolvemos los 4 outputs (texto, vista, mascota y figura del mapa)
        return vig, cuerpo, mascot, fig

    except Exception as e:
        import traceback
        traceback.print_exc()
        return (
            "", 
            html.Div(f"Error interno: {e}", className="bl-error"), 
            comp_mascota_reactiva("Regular"),
            go.Figure()
        )
    try:
        region = region or DEFAULT_REGION
        estado = estado_desde_region(region, station)
        
        # 1. Generar solo la figura de Plotly
        fig = go.Figure() # Gráfico vacío por si falla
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
            # Forzar autosize para que llene el contenedor
            fig.update_layout(autosize=True, margin={"r":0,"t":0,"l":0,"b":0})

        # 2. Construir la vista de texto (sin inyectarle el mapa)
        modo_activo = modo if modo in ("usual", "tecnico") else "usual"
        vig, _dias, cuerpo = construir_vista(
            estado, 0, "general",
            modo=modo_activo,
            incluir_mapa=False,
            comunas_limpias=_comunas_limpias(region),
            mapa_personalizado=None, # <-- Ya no inyectamos el mapa aquí
        )

        # 3. Mascota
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

        # Devolvemos los 4 outputs (texto, vista, mascota y figura del mapa)
        return vig, cuerpo, mascot, fig

    except Exception as e:
        import traceback
        traceback.print_exc()
        return (
            "", 
            html.Div(f"Error interno: {e}", className="bl-error"), 
            comp_mascota_reactiva("Regular"),
            go.Figure()
        )
    try:
        region = region or DEFAULT_REGION
        estado = estado_desde_region(region, station)
        
        df = current_data(region)
        mapa = None
        if df is not None and not df.empty:
            gec = condiciones_24h(df)
            latest = latest_rows(df)
            est_sel = station or default_station_for(region)
            fig = choropleth_figure(
                latest, theme or "light",
                est_sel, {"station": est_sel},
                region, gec,
            )
            fig.update_layout(autosize=True, margin={"r":0,"t":0,"l":0,"b":0})
            
            mapa = panel(
                "Mapa de estaciones por comuna",
                dcc.Graph(
                    figure=fig, 
                    config={"displayModeBar": False, "responsive": True}
                ),
                sub="Color: condición GEC (promedio 24 h)",
                cls="grow",
            )

        modo_activo = modo if modo in ("usual", "tecnico") else "usual"
        vig, _dias, cuerpo = construir_vista(
            estado, 0, "general",
            modo=modo_activo,
            incluir_mapa=False,
            comunas_limpias=_comunas_limpias(region),
            mapa_personalizado=mapa,
        )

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

        return vig, cuerpo, mascot

    except Exception as e:
        import traceback
        traceback.print_exc()
        return (
            "", 
            html.Div(f"Error interno: {e}", className="bl-error"), 
            comp_mascota_reactiva("Regular")
        )
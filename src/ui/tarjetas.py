from __future__ import annotations

from functools import lru_cache

import pandas as pd
from dash import html

from src.datos import pronostico, series
from src.datos.geo import normalizar
from src.dominio import comuna, gases
from src.dominio.aqi import POLLUTANTS
from src.dominio.clima_comunal import cielo_wmo, hora_actual
from src.dominio.escalas import Escalas, comparar
from src.dominio.lugares import PAIS
from src.ui.boletin import CIELOS
from src.ui.components import num
from src.ui.escalas import comp_escalas, leer
from src.ui.estado import aviso_episodio

GUIA_NO2 = POLLUTANTS["no2"][1]


def _cabeza(nombre: str, sub: str, grande: str, etiqueta: str = "") -> html.Div:
    return html.Div([
        html.Div([html.Div(nombre, className="tip-name"), html.Div(sub, className="tip-sub")]),
        html.Div([html.Span(grande, className="tip-big"), html.Span(etiqueta, className="tip-big-label")],
                 className="tip-bigbox"),
    ], className="tip-head")


def _condicion(cond, esc: Escalas | None, escala: str | None, estimada: bool = False) -> html.Div:
    if not isinstance(cond, str):
        return html.Div("Sin datos de MP2,5", className="tip-line")
    lec = leer(cond, esc, escala)
    return html.Div([
        html.Span(f"{lec.nombre}{' · estimado' if estimada else ''}",
                  className=f"tip-cond {lec.clase}{' is-estimado' if estimada else ''}"),
        html.Span(lec.titular, className="tip-consejo"),
        comp_escalas(cond, esc),
    ], className="tip-aire")


def _fila(etiqueta: str, valor, unidad: str = "", guia: float | None = None) -> html.Div | None:
    if valor is None or pd.isna(valor):
        return None
    extra = []
    if guia:
        pct = valor / guia * 100
        extra = [html.Span(html.I(style={"width": f"{min(pct, 100):.0f}%"}), className="tip-bar"),
                 html.Span(f"{pct:.0f} %", className="tip-pct over" if pct > 100 else "tip-pct")]
    return html.Div([
        html.Span(etiqueta, className="tip-k"),
        html.Span([html.Span(num(valor, 1), className="tip-v"), html.Span(f" {unidad}", className="unit")],
                  className="tip-val"),
        html.Span(extra, className="tip-x"),
    ], className="tip-row")


def _aire(r) -> list:
    return [
        _fila("MP2,5 · 24 h", r.pm25_24, "µg/m³", POLLUTANTS["pm25"][1]),
        _fila("MP10 · 24 h", r.pm10_24, "µg/m³", POLLUTANTS["pm10"][1]),
        _fila("O₃ · 8 h", r.o3, "ppb", gases.GUIA_O3),
        _fila("NO₂ · 8 h", r.no2, "ppb", GUIA_NO2),
    ]


def _pie() -> html.Div:
    return html.Div([
        html.Span(["Mantén ", html.Kbd("Shift"), " para ver las cifras"], className="brief"),
        html.Span(["Barras: % de la guía OMS 2021 · suelta ", html.Kbd("Shift")], className="tech"),
    ], className="tip-foot")


def _tarjeta_comuna(r, escala: str | None, breve: bool) -> html.Div:
    cielo = cielo_wmo(r.codigo)
    medida = isinstance(r.estacion, str)
    estimada = not medida and isinstance(r.est_cond, str)
    tecnico = [html.Div(f"Aire de la estación {r.estacion}, a {r.km:.0f} km", className="tip-sec") if medida else None,
               *(_aire(r) if medida else []),
               html.Div("Modelo CAMS · 24 h (estimado)", className="tip-sec") if isinstance(r.est_cond, str) else None,
               _fila("MP2,5", r.est_pm25, "µg/m³", POLLUTANTS["pm25"][1]),
               _fila("MP10", r.est_pm10, "µg/m³", POLLUTANTS["pm10"][1]),
               html.Div(f"Modelo Open-Meteo · HR {r.RH:.0f} % · viento {r.ws:.0f} km/h desde {r.wd:.0f}° · "
                        f"precipitación {r.precip:.1f} mm/h", className="tip-line")]
    return html.Div([
        _cabeza(r.comuna, f"{CIELOS[cielo]} {cielo}", f"{r.T:.0f}°"),
        _condicion(r.est_cond, comparar(r.est_pm25, r.est_pm10), escala, True) if estimada
        else _condicion(r.cond, comparar(r.pm25_24, r.pm10_24, r.o3), escala),
        html.Div(aviso_episodio(*r.episodio), className="tip-line") if isinstance(r.episodio, tuple) else None,
        html.Div(f"Lluvia {r.prob_lluvia:.0f} % · viento {r.ws:.0f} km/h", className="tip-line brief"),
        *([] if breve else [html.Div(tecnico, className="tech"), _pie()]),
    ], className="tip", **{"data-tip": f"co:{normalizar(r.comuna)}"})


def _tarjeta_estacion(r, escala: str | None, breve: bool) -> html.Div:
    tecnico = [*_aire(r),
               html.Div(f"Medido {r.timestamp:%d/%m %H:%M} · determina "
                        f"{r.det} · SINCA, dato preliminar", className="tip-line") if isinstance(r.det, str) else None,
               html.Div(f"Temperatura {num(r.temp, 1)} °C · HR {num(r.humedad, 0)} % · modelo Open-Meteo",
                        className="tip-line")]
    return html.Div([
        _cabeza(r.estacion, f"Estación de monitoreo · {r.comuna}", f"{num(r.temp, 0)}°" if pd.notna(r.temp) else ""),
        _condicion(r.cond, comparar(r.pm25_24, r.pm10_24, r.o3), escala),
        *([] if breve else [html.Div(tecnico, className="tech"), _pie()]),
    ], className="tip", **{"data-tip": f"st:{r.estacion}"})


@lru_cache(maxsize=32)
def _banco(region: str, escala: str | None, _datos: str, _pronostico: int, _hora) -> tuple:
    estaciones = comuna.con_temperatura(comuna.estaciones_region(region))
    comunas = comuna.comunas_region(region)
    breve = region == PAIS  # son más de 400 tarjetas: con el detalle pesarían 3 MB
    return (*(_tarjeta_comuna(r, escala, breve) for r in comunas.itertuples()),
            *(_tarjeta_estacion(r, escala, breve) for r in estaciones.itertuples()))


def banco(region: str | None, escala: str | None = None) -> list:
    if not region:
        return []
    return list(_banco(region, escala, series.data_key(), pronostico.version(), hora_actual()))

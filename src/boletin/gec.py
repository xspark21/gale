"""Puente entre el dashboard técnico y la escala oficial (Plan GEC 2026) que define el prototipo.

Toda la app clasifica igual: condición = la más desfavorable entre MP10 y MP2,5, ambos como promedio de 24 h.
El ICA (escala EPA) sigue como número de referencia, pero ya no define categorías."""
from __future__ import annotations

import logging
from datetime import datetime

import pandas as pd

from src.boletin import prototipo as proto

log = logging.getLogger("gec")
CONDICIONES = tuple(proto.CONDICIONES)
ACCIONES = proto.ACCIONES
NEUTRO = "#9aa0a6"


def _nivel(valor: float, contaminante: str) -> int:
    n = 0
    for k, u in enumerate(reversed(proto.UMBRALES), start=1):  # Regular … Emergencia
        if valor >= getattr(u, contaminante):
            n = k
    return n


def clasificar(pm10: float, pm25: float):
    """(nivel 0-4, condición, contaminante determinante). Tolera NaN (contaminante no medido) y no exige PM10 >= PM2,5."""
    n10, n25 = _nivel(pm10, "pm10"), _nivel(pm25, "pm25")
    det = "MP2,5 y MP10" if (n10 == n25 and n25 > 0) else ("MP10" if n10 > n25 else "MP2,5")
    n = max(n10, n25)
    return n, CONDICIONES[n], det


def color(cond: str) -> str:
    return proto.ESTILO[cond][0] if cond in proto.ESTILO else NEUTRO


def condiciones_24h(df: pd.DataFrame) -> pd.DataFrame:
    """Índice `estacion`; columnas pm10, pm25 (promedio de las últimas 24 mediciones), nivel, cond, det."""
    w = df.sort_values("timestamp").groupby("estacion").tail(24)
    # una estación que mide solo MP2,5 (o solo MP10) se clasifica con lo que tiene; el que falta cuenta como nivel 0
    m = w.groupby("estacion")[["pm10", "pm25"]].mean().dropna(how="all")
    res = [clasificar(a, b) for a, b in zip(m["pm10"], m["pm25"])]
    m["nivel"] = [r[0] for r in res]
    m["cond"] = [r[1] for r in res]
    m["det"] = [r[2] for r in res]
    return m


def rangos() -> list[tuple[str, str]]:
    """(condición, umbrales en µg/m³) para la leyenda del mapa."""
    u = list(reversed(proto.UMBRALES))
    out = [("Bueno", f"MP2,5 < {u[0].pm25:g} · MP10 < {u[0].pm10:g}")]
    out += [(x.condicion, f"MP2,5 ≥ {x.pm25:g} · MP10 ≥ {x.pm10:g}") for x in u]
    return out


def ahora_local() -> datetime:
    return datetime.now(proto.TZ_LOCAL)


def pronostico_hoy() -> dict | None:
    """Primer día del pronóstico vigente (estado.json / FUENTE_DATOS), o None si no hay: la portada no debe caerse por esto."""
    try:
        est = proto.parse_estado(proto.estado_a_json(proto.obtener_estado()), proto.hoy_local())
        _, etiqueta, pron = est.dias[0]
        clas = proto.clasificar(pron.pm10, pron.pm25)
        return {"cond": clas.condicion, "etiqueta": etiqueta, "pm25": pron.pm25, "pm10": pron.pm10, "demo": est.demo,
                "frase": proto.ACCIONES[clas.condicion]["general"][0]}
    except Exception as e:
        log.warning("Sin pronóstico GEC para la portada: %s", e)
        return None

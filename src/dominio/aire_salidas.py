"""«Tu aire»: el MP2,5 medido al registrar las salidas de un mes y su condición GEC."""
from __future__ import annotations

from collections import Counter

from src.dominio import bitacora
from src.dominio.aqi import POLLUTANTS
from src.dominio.exposicion import PERFILES_ACTIVIDAD
from src.dominio.gec import CONDICIONES

GUIA_PM25 = float(POLLUTANTS["pm25"][1])


def promedio_pm25(regs: list[dict]) -> float | None:
    """MP2,5 medido al registrar cada salida, ponderado por su duración; las guardadas sin esa medición no cuentan."""
    pares = [(r["pm25_aire"], r.get("duracion_min") or 0.0) for r in regs if r.get("pm25_aire") is not None]
    minutos = sum(m for _, m in pares)
    return sum(c * m for c, m in pares) / minutos if minutos else None


def _mes_anterior(año: int, mes: int, n: int) -> tuple[int, int]:
    k = año * 12 + mes - 1 - n
    return k // 12, k % 12 + 1


def resumen(todos: list[dict], año: int, mes: int) -> dict:
    regs = bitacora.del_mes(todos, año, mes)
    condiciones = Counter(r.get("condicion_aire") for r in regs)
    minutos: Counter = Counter()
    for r in regs:
        minutos[r.get("actividad") or "Caminata"] += r.get("duracion_min") or 0.0
    meses = []
    for n in range(5, -1, -1):
        a, m = _mes_anterior(año, mes, n)
        meses.append({"año": a, "mes": m, "pm25": promedio_pm25(bitacora.del_mes(todos, a, m))})
    return {
        "n": len(regs),
        "pm25": promedio_pm25(regs),
        "con_pm25": sum(r.get("pm25_aire") is not None for r in regs),
        "condiciones": [(c, condiciones[c]) for c in CONDICIONES if condiciones[c]],
        "sin_condicion": sum(v for c, v in condiciones.items() if c not in CONDICIONES),
        "minutos": [(a, minutos[a]) for a in PERFILES_ACTIVIDAD if minutos[a]],
        "meses": meses,
    }

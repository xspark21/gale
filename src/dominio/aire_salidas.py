"""«Tu aire»: el MP2,5 del día de las salidas de un mes y su condición GEC."""
from __future__ import annotations

from collections import Counter

from src.dominio import bitacora
from src.dominio.actividades import ACTIVIDADES
from src.dominio.aqi import POLLUTANTS
from src.dominio.gec import CONDICIONES

GUIA_PM25 = float(POLLUTANTS["pm25"][1])


def _medido(r: dict) -> dict | None:
    a = bitacora.aire_del_dia(r)
    return a if a and not a["estimado"] else None


def promedio_pm25(regs: list[dict]) -> float | None:
    """MP2,5 medido el día de cada salida, ponderado por su duración; lo estimado y las salidas sin dato no cuentan."""
    pares = [(a["pm25"], r.get("duracion_min") or 0.0) for r in regs if (a := _medido(r))]
    minutos = sum(m for _, m in pares)
    return sum(c * m for c, m in pares) / minutos if minutos else None


def _mes_anterior(año: int, mes: int, n: int) -> tuple[int, int]:
    k = año * 12 + mes - 1 - n
    return k // 12, k % 12 + 1


def resumen(todos: list[dict], año: int, mes: int) -> dict:
    regs = bitacora.del_mes(todos, año, mes)
    condiciones = Counter((bitacora.aire_del_dia(r) or {}).get("condicion") for r in regs)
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
        "con_pm25": sum(_medido(r) is not None for r in regs),
        "condiciones": [(c, condiciones[c]) for c in CONDICIONES if condiciones[c]],
        "sin_condicion": sum(v for c, v in condiciones.items() if c not in CONDICIONES),
        "minutos": [(a, minutos[a]) for a in ACTIVIDADES if minutos[a]],
        "meses": meses,
    }

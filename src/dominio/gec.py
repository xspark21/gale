"""Escala GEC 2026: manda el peor de MP10 y MP2,5. El ICA de la EPA es solo referencia."""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date

import pandas as pd

CONDICIONES = ("Bueno", "Regular", "Alerta", "Preemergencia", "Emergencia")


@dataclass(frozen=True)
class Umbral:
    condicion: str
    pm10: float
    pm25: float
    icap: int


UMBRALES = (  # de mayor a menor: categoria_de toma el primero que se alcanza
    Umbral("Emergencia", 330, 170, 500),
    Umbral("Preemergencia", 230, 110, 300),
    Umbral("Alerta", 180, 80, 200),
    Umbral("Regular", 130, 50, 100),
)

COLORES = {
    "Bueno": ("#2e9e5b", "#ffffff"),
    "Regular": ("#f2c230", "#222222"),
    "Alerta": ("#f28c28", "#222222"),
    "Preemergencia": ("#d64545", "#ffffff"),
    "Emergencia": ("#7b1f4b", "#ffffff"),
}
NEUTRO = "#9aa0a6"


@dataclass(frozen=True)
class Clasificacion:
    condicion: str
    cond_pm10: str | None
    cond_pm25: str | None
    determinante: str

    @property
    def nivel(self) -> int:
        return CONDICIONES.index(self.condicion)


def _medido(v) -> bool:
    return v is not None and not (isinstance(v, float) and math.isnan(v))


def categoria_de(valor: float, contaminante: str) -> str:
    for u in UMBRALES:
        if valor >= getattr(u, contaminante):
            return u.condicion
    return "Bueno"


def clasificar(pm10: float | None, pm25: float | None) -> Clasificacion:
    c10 = categoria_de(pm10, "pm10") if _medido(pm10) else None
    c25 = categoria_de(pm25, "pm25") if _medido(pm25) else None
    r10 = CONDICIONES.index(c10) if c10 else -1
    r25 = CONDICIONES.index(c25) if c25 else -1
    if r10 == r25:
        det = "MP10 y MP2,5"
    else:
        det = "MP10" if r10 > r25 else "MP2,5"
    return Clasificacion(CONDICIONES[max(r10, r25, 0)], c10, c25, det)


def color(cond: str) -> str:
    return COLORES[cond][0] if cond in COLORES else NEUTRO


def en_periodo_gec(d: date) -> bool:
    return 5 <= d.month <= 8


def condiciones_24h(df: pd.DataFrame) -> pd.DataFrame:
    """Ventana de tiempo, no de filas: con huecos promedia menos horas y n_horas lo muestra."""
    fin = df.groupby("estacion")["timestamp"].transform("max")
    w = df[df["timestamp"] > fin - pd.Timedelta(hours=24)]
    m = w.groupby("estacion")[["pm10", "pm25"]].mean().dropna(how="all")
    con_dato = w[["pm10", "pm25"]].notna().any(axis=1)
    m["n_horas"] = con_dato.groupby(w["estacion"]).sum().reindex(m.index).astype(int)
    clas = [clasificar(a, b) for a, b in zip(m["pm10"], m["pm25"])]
    m["nivel"] = [c.nivel for c in clas]
    m["cond"] = [c.condicion for c in clas]
    m["det"] = [c.determinante for c in clas]
    return m


def rangos() -> list[tuple[str, str]]:
    u = list(reversed(UMBRALES))
    out = [("Bueno", f"MP2,5 < {u[0].pm25:g} · MP10 < {u[0].pm10:g}")]
    out += [(x.condicion, f"MP2,5 ≥ {x.pm25:g} · MP10 ≥ {x.pm10:g}") for x in u]
    return out

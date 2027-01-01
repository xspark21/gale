from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

import pandas as pd

from src.dominio import gec
from src.dominio.hora import hoy_local

_DIAS = ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo")


@dataclass(frozen=True)
class Dia:
    region: str
    estacion: str
    medido: datetime
    pm10: float
    pm25: float

    @property
    def clas(self) -> gec.Clasificacion:
        return gec.clasificar(self.pm10, self.pm25)

    @property
    def etiqueta(self) -> str:
        d, hoy = self.medido.date(), hoy_local()
        nombre = "Hoy" if d == hoy else "Ayer" if d == hoy - timedelta(days=1) else _DIAS[d.weekday()]
        return f"{nombre} {d:%d/%m}"


def dia_de(fila: pd.Series) -> Dia:
    """De una fila de `comuna.estaciones_region`, sin volver a leer: la estación, su hora y su promedio van juntos."""
    return Dia(region=fila["region"], estacion=fila["estacion"], medido=fila["timestamp"].to_pydatetime(),
               pm10=float(fila["pm10_24"]), pm25=float(fila["pm25_24"]))

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from src.datos.series import current_data, serie_de
from src.dominio import gec
from src.dominio.hora import TZ_LOCAL, hoy_local

_DIAS = ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo")


@dataclass(frozen=True)
class Dia:
    region: str
    estacion: str
    medido: datetime
    pm10: float
    pm25: float
    n_horas: int

    @property
    def clas(self) -> gec.Clasificacion:
        return gec.clasificar(self.pm10, self.pm25)

    @property
    def etiqueta(self) -> str:
        d, hoy = self.medido.date(), hoy_local()
        nombre = "Hoy" if d == hoy else "Ayer" if d == hoy - timedelta(days=1) else _DIAS[d.weekday()]
        return f"{nombre} {d:%d/%m}"


def condicion_de_region(region: str, estacion: str | None = None) -> Dia:
    df = current_data(region)
    if df.empty:
        raise ValueError(f"Sin datos para {region}.")
    estacion, serie = serie_de(df, estacion, region)
    serie = serie.sort_values("timestamp")
    if serie.empty:
        raise ValueError(f"Sin mediciones de estación en {region}.")

    fila = serie.iloc[-1]
    g = gec.condiciones_24h(serie).iloc[0]
    medido = fila["timestamp"].to_pydatetime()
    if medido.tzinfo is None:  # las observaciones traen hora de Chile sin zona
        medido = medido.replace(tzinfo=TZ_LOCAL)

    return Dia(
        region=region, estacion=estacion, medido=medido,
        pm10=float(g["pm10"]), pm25=float(g["pm25"]), n_horas=int(g["n_horas"]),
    )

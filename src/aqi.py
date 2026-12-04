"""Índice de Calidad del Aire (escala EPA) y valores guía OMS."""
from __future__ import annotations

# (límite superior, categoría, recomendación)
AQI_LEVELS = [
    (50, "Buena", "Sin restricciones para actividades al aire libre."),
    (100, "Moderada", "Personas muy sensibles deberían reducir el esfuerzo prolongado al aire libre."),
    (150, "Dañina para sensibles", "Niños, adultos mayores y personas con asma deben limitar la actividad exterior."),
    (200, "Dañina", "Toda la población debe reducir la actividad física al aire libre."),
    (300, "Muy dañina", "Evitar actividades al aire libre."),
    (500, "Peligrosa", "Permanecer en interiores con las ventanas cerradas."),
]

# Cortes de PM2.5 (µg/m³) a ICA (EPA 2024)
_PM25_BREAKPOINTS = [
    (0.0, 9.0, 0, 50),
    (9.1, 35.4, 51, 100),
    (35.5, 55.4, 101, 150),
    (55.5, 125.4, 151, 200),
    (125.5, 225.4, 201, 300),
    (225.5, 500.0, 301, 500),
]

# Valores guía OMS 2021 de 24 h: clave -> (nombre, guía, unidad, decimales)
POLLUTANTS = {
    "pm25": ("PM2.5", 15, "µg/m³", 1),
    "pm10": ("PM10", 45, "µg/m³", 1),
    "o3": ("O₃", 100, "µg/m³", 0),
    "no2": ("NO₂", 25, "µg/m³", 1),
    "so2": ("SO₂", 40, "µg/m³", 1),
    "co": ("CO", 4, "mg/m³", 2),
}


def pm25_to_aqi(pm25: float) -> int:
    pm25 = max(0.0, round(float(pm25), 1))
    for c_lo, c_hi, i_lo, i_hi in _PM25_BREAKPOINTS:
        if pm25 <= c_hi:
            return round((i_hi - i_lo) / (c_hi - c_lo) * (max(pm25, c_lo) - c_lo) + i_lo)
    return 500


def aqi_category(aqi: float) -> dict:
    for limit, label, advice in AQI_LEVELS:
        if aqi <= limit:
            return {"label": label, "advice": advice}
    return {"label": AQI_LEVELS[-1][1], "advice": AQI_LEVELS[-1][2]}

def pm25_breakpoint(pm25: float) -> tuple[float, tuple[float, float, int, int]]:
    breaks = [
        (0.0, 12.0, 0, 50),
        (12.1, 35.4, 51, 100),
        (35.5, 55.4, 101, 150),
        (55.5, 150.4, 151, 200),
        (150.5, 250.4, 201, 300),
        (250.5, 350.4, 301, 400),
        (350.5, 500.4, 401, 500),
    ]
    for c_lo, c_hi, i_lo, i_hi in breaks:
        if pm25 <= c_hi:
            return round(pm25, 1), (c_lo, c_hi, i_lo, i_hi)
    return round(pm25, 1), (350.5, 500.4, 401, 500)
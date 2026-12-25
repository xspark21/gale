"""Contaminantes con su guía OMS."""
from __future__ import annotations

# guías OMS 2021: MP y NO₂ de 24 h; O₃ de 8 h (100 µg/m³ ≈ 51 ppb). NO₂: 25 µg/m³ ≈ 13 ppb
POLLUTANTS = {
    "pm25": ("MP2,5", 15, "µg/m³", 1),
    "pm10": ("MP10", 45, "µg/m³", 1),
    "o3": ("O₃", 51, "ppb", 1),
    "no2": ("NO₂", 13, "ppb", 1),
}

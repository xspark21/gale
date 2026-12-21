from __future__ import annotations

# EPA 2024
_PM25_BREAKPOINTS = [
    (0.0, 9.0, 0, 50),
    (9.1, 35.4, 51, 100),
    (35.5, 55.4, 101, 150),
    (55.5, 125.4, 151, 200),
    (125.5, 225.4, 201, 300),
    (225.5, 500.0, 301, 500),
]

# guías OMS 2021: MP y NO₂ de 24 h; O₃ de 8 h (100 µg/m³ ≈ 51 ppb). NO₂: 25 µg/m³ ≈ 13 ppb
POLLUTANTS = {
    "pm25": ("MP2,5", 15, "µg/m³", 1),
    "pm10": ("MP10", 45, "µg/m³", 1),
    "o3": ("O₃", 51, "ppb", 1),
    "no2": ("NO₂", 13, "ppb", 1),
}


def pm25_to_aqi(pm25: float) -> int:
    pm25 = max(0.0, round(float(pm25), 1))
    for c_lo, c_hi, i_lo, i_hi in _PM25_BREAKPOINTS:
        if pm25 <= c_hi:
            return round((i_hi - i_lo) / (c_hi - c_lo) * (max(pm25, c_lo) - c_lo) + i_lo)
    return 500

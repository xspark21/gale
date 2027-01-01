from __future__ import annotations

ACTIVIDADES = {
    "Caminata": {"descripcion": "Paso urbano o parque", "min_por_km": 12.0, "min_defecto": 45.0},
    "Trekking": {"descripcion": "Ascenso en sendero o cerro", "min_por_km": 18.0, "min_defecto": 120.0},
    "Trote": {"descripcion": "Carrera aeróbica continua", "min_por_km": 6.0, "min_defecto": 40.0},
}


def duracion(actividad: str, minutos: float | None, km: float | None) -> tuple[float, str | None]:
    """(minutos, de dónde salen si no se anotaron)."""
    a = ACTIVIDADES[actividad]
    if minutos and minutos > 0:
        return float(minutos), None
    if km and km > 0:
        return round(float(km) * a["min_por_km"], 1), "según la distancia"
    return a["min_defecto"], "por defecto"

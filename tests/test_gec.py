"""Pruebas unitarias de clasificación GEC 2026 RM, validación física y escenarios."""
import pytest

from prototipo_calidad_aire1 import (
    cargar_catalogo,
    clasificar,
    estado_de_escenario,
    parse_estado,
)


@pytest.mark.parametrize(
    "pm10,pm25,esperado,determinante",
    [
        (40, 15, "Bueno", "PM10 y PM2,5"),
        (129.9, 49.9, "Bueno", "PM10 y PM2,5"),
        (130.0, 49.9, "Regular", "PM10"),
        (129.9, 50.0, "Regular", "PM2,5"),
        (180.0, 50.0, "Alerta", "PM10"),
        (150.0, 80.0, "Alerta", "PM2,5"),
        (230.0, 80.0, "Preemergencia", "PM10"),
        (170.0, 110.0, "Preemergencia", "PM2,5"),
        (330.0, 110.0, "Emergencia", "PM10"),
        (250.0, 170.0, "Emergencia", "PM2,5"),
    ],
)
def test_umbrales_gec_exactos(pm10, pm25, esperado, determinante):
    res = clasificar(pm10, pm25)
    assert res.condicion == esperado
    assert res.determinante == determinante


def test_inconsistencia_fisica_pm10_menor_pm25():
    with pytest.raises(ValueError, match="PM10 no puede ser menor que PM2,5"):
        clasificar(pm10=45, pm25=50)


def test_valores_fuera_de_rango():
    with pytest.raises(ValueError):
        clasificar(pm10=-5, pm25=10)
    with pytest.raises(ValueError):
        clasificar(pm10=2500, pm25=100)


def test_todos_los_escenarios_validos():
    catalogo = cargar_catalogo()
    assert len(catalogo) >= 5
    for clave in catalogo:
        data = estado_de_escenario(clave)
        est = parse_estado(data)
        assert 1 <= len(est.dias) <= 7
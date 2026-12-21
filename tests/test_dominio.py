import pytest

from src.dominio.aqi import pm25_to_aqi
from src.dominio.exposicion import calcular_factor_altura, estimar_exposicion


@pytest.mark.parametrize("pm25,ica", [(0, 0), (9.0, 50), (35.4, 100), (55.4, 150), (600, 500)])
def test_ica_en_los_cortes(pm25, ica):
    assert pm25_to_aqi(pm25) == ica


def test_altitud_no_reduce_en_el_valle_y_tiene_piso():
    assert calcular_factor_altura(500, "Bueno") == (1.0, 0)
    assert calcular_factor_altura(5000, "Bueno")[0] == 0.45
    assert calcular_factor_altura(5000, "Emergencia")[0] == 0.65


def test_descuento_por_altura_nunca_llega_a_100():
    # la migración de almacen.py pone en 0 todo descuento >= 100: ninguna cota real puede darlo
    for cota in range(0, 6001, 25):
        for cond in ("Bueno", "Regular", "Alerta", "Preemergencia", "Emergencia"):
            pct = calcular_factor_altura(cota, cond)[1]
            assert pct == 0 if cota <= 650 else 0 < pct <= 55


def test_dosis_es_concentracion_por_volumen():
    r = estimar_exposicion("Trote", pm25_base=40, pm10_base=80, duracion_min=60, altitud_m=500)
    assert r.pm25_inhalado_ug == pytest.approx(120.0)

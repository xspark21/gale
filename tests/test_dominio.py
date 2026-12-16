import math

import pytest

from src.dominio.aqi import pm25_breakpoint, pm25_to_aqi
from src.dominio.condicion import cielo_estimado, rumbo, ventilacion_por_viento
from src.dominio.exposicion import calcular_factor_altura, estimar_exposicion


@pytest.mark.parametrize("pm25,ica", [(0, 0), (9.0, 50), (35.4, 100), (55.4, 150), (600, 500)])
def test_ica_en_los_cortes(pm25, ica):
    assert pm25_to_aqi(pm25) == ica


def test_tramo_ica_coincide_con_valor():
    pm, (c_lo, c_hi, i_lo, i_hi) = pm25_breakpoint(40.0)
    assert c_lo <= pm <= c_hi
    assert i_lo <= pm25_to_aqi(pm) <= i_hi


def test_altitud_no_reduce_en_el_valle_y_tiene_piso():
    assert calcular_factor_altura(500, "Bueno")[0] == 1.0
    assert calcular_factor_altura(5000, "Bueno")[0] == 0.45
    assert calcular_factor_altura(5000, "Emergencia")[0] == 0.65


def test_dosis_es_concentracion_por_volumen():
    r = estimar_exposicion("Trote", pm25_base=40, pm10_base=80, duracion_min=60, altitud_m=500)
    assert r.volumen_aire_m3 == pytest.approx(3.0)
    assert r.pm25_inhalado_ug == pytest.approx(120.0)
    assert not math.isnan(r.equiv_cigarrillos_actividad)


@pytest.mark.parametrize("grados,esperado", [(0, "N"), (44, "NE"), (180, "S"), (350, "N"), (float("nan"), "N")])
def test_rumbo(grados, esperado):
    assert rumbo(grados) == esperado


def test_cielo_y_ventilacion():
    assert cielo_estimado(40, 2.0) == "Lluvia"
    assert cielo_estimado(80, 0) == "Nublado"
    assert cielo_estimado(30, 0) == "Despejado"
    assert ventilacion_por_viento(0.5) == "Mala"
    assert ventilacion_por_viento(4.0) == "Buena"

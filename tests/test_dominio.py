import pytest

from src.dominio import interpretacion as interp
from src.dominio.escalas import comparar, ica_epa
from src.dominio.exposicion import calcular_factor_altura, estimar_exposicion


@pytest.mark.parametrize("pm25,ica", [(0, 0), (9.0, 50), (35.4, 100), (55.4, 150), (600, 500)])
def test_ica_en_los_cortes(pm25, ica):
    assert ica_epa(pm25, "pm25")[0] == ica


@pytest.mark.parametrize("contaminante,valor,esperado", [
    ("pm25", 9.09, (50, 0)), ("pm25", 9.1, (51, 1)), ("pm25", 35.49, (100, 1)), ("pm25", 35.5, (101, 2)),
    ("pm25", 55.5, (151, 3)), ("pm25", 125.5, (201, 4)), ("pm25", 225.5, (301, 5)),
    ("pm10", 54.9, (50, 0)), ("pm10", 155, (101, 2)), ("pm10", 425, (301, 5)),
    ("o3", 70.9, (100, 1)), ("o3", 71, (101, 2)), ("o3", 78.5, (126, 2)), ("o3", 201, (301, 5)),
])
def test_ica_trunca_y_cambia_de_tramo_como_la_epa(contaminante, valor, esperado):
    assert ica_epa(valor, contaminante) == esperado


def test_cada_escala_toma_el_peor_contaminante():
    nan = float("nan")
    calama = comparar(12, 108.8, nan)
    assert (calama.epa.categoria, calama.epa.determinante) == ("Moderado", "MP10")
    assert calama.oms.determinante == "MP10" and calama.oms.veces == pytest.approx(2.42, abs=0.01)
    assert comparar(15, 45, 51).oms.supera is False
    assert comparar(nan, None, nan) is None


def test_bueno_en_chile_no_promete_aire_limpio_si_la_epa_marca_naranjo():
    for esc in (comparar(40, 60), comparar(10, 30, 75.4)):
        assert esc.epa.nivel == 2
        assert interp.nivel_consejo("Bueno", esc) == "Regular"
        assert "grupos sensibles" in interp.titular("Bueno", esc)
    assert "OMS" in interp.titular("Bueno", comparar(22, 35))
    assert interp.titular("Bueno", comparar(5, 10)) == interp.consejo("Bueno")[0]
    assert interp.nivel_consejo("Alerta", comparar(90, 100)) == "Alerta"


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

import pytest

from src.dominio import interpretacion as interp
from src.dominio.actividades import duracion
from src.dominio.escalas import comparar, ica_epa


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


@pytest.mark.parametrize(("minutos", "km", "esperado"), [
    (75, 4, (75.0, None)), (None, 5, (60.0, "según la distancia")), (None, None, (45.0, "por defecto"))])
def test_duracion_de_una_salida(minutos, km, esperado):
    assert duracion("Caminata", minutos, km) == esperado

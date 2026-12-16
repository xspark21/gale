import pandas as pd
import pytest

from src.dominio import gec

NAN = float("nan")


@pytest.mark.parametrize(
    "pm10,pm25,esperado,determinante",
    [
        (40, 15, "Bueno", "MP10 y MP2,5"),
        (129.9, 49.9, "Bueno", "MP10 y MP2,5"),
        (130.0, 49.9, "Regular", "MP10"),
        (129.9, 50.0, "Regular", "MP2,5"),
        (180.0, 50.0, "Alerta", "MP10"),
        (150.0, 80.0, "Alerta", "MP2,5"),
        (230.0, 80.0, "Preemergencia", "MP10"),
        (170.0, 110.0, "Preemergencia", "MP2,5"),
        (330.0, 110.0, "Emergencia", "MP10"),
        (250.0, 170.0, "Emergencia", "MP2,5"),
    ],
)
def test_umbrales_exactos(pm10, pm25, esperado, determinante):
    res = gec.clasificar(pm10, pm25)
    assert res.condicion == esperado
    assert res.determinante == determinante
    assert res.nivel == gec.CONDICIONES.index(esperado)


def test_tolera_contaminante_no_medido():
    assert gec.clasificar(NAN, 90).condicion == "Alerta"
    assert gec.clasificar(NAN, 90).determinante == "MP2,5"
    assert gec.clasificar(200, None).determinante == "MP10"
    assert gec.clasificar(NAN, 10).cond_pm10 is None


def _serie(estacion: str, horas: list[int], pm25: float) -> pd.DataFrame:
    t0 = pd.Timestamp("2026-07-01 00:00")
    return pd.DataFrame({
        "timestamp": [t0 + pd.Timedelta(hours=h) for h in horas],
        "estacion": estacion, "pm10": pm25 * 2, "pm25": pm25,
    })


def test_ventana_24h_es_de_tiempo_y_no_de_filas():
    # 10 h con 100 µg/m³ hace dos días y 10 h con 20 µg/m³ en el último día: solo cuentan las últimas
    df = pd.concat([_serie("A", list(range(0, 10)), 100), _serie("A", list(range(40, 50)), 20)])
    res = gec.condiciones_24h(df)
    assert res.loc["A", "pm25"] == 20
    assert res.loc["A", "n_horas"] == 10
    assert res.loc["A", "cond"] == "Bueno"


def test_ventana_24h_por_estacion():
    df = pd.concat([_serie("A", list(range(0, 24)), 60), _serie("B", list(range(10, 34)), 10)])
    res = gec.condiciones_24h(df)
    assert res.loc["A", "cond"] == "Regular"
    assert res.loc["B", "cond"] == "Bueno"
    assert list(res["n_horas"]) == [24, 24]


def test_periodo_gec_mayo_a_agosto():
    from datetime import date
    assert gec.en_periodo_gec(date(2026, 6, 15))
    assert not gec.en_periodo_gec(date(2026, 12, 16))

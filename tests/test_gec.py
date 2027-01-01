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


def test_la_condicion_usa_la_ultima_media_movil_y_no_la_promedia():
    # el episodio empezó hace poco: la media de 24 h ya llegó a 85, aunque el promedio de las publicadas sea 23
    df = pd.concat([_serie("A", list(range(0, 23)), 20), _serie("A", [23], 85), _serie("B", list(range(10, 34)), 10)])
    res = gec.condiciones_24h(df.sample(frac=1, random_state=1))
    assert (res.loc["A", "pm25"], res.loc["A", "cond"]) == (85, "Alerta")
    assert (res.loc["B", "pm25"], res.loc["B", "cond"]) == (10, "Bueno")


@pytest.mark.parametrize(("atraso", "cond"), [(6, "Alerta"), (7, "Bueno")])
def test_un_mp10_atrasado_vale_mientras_cubra_18_de_las_24_horas(atraso, cond):
    df = _serie("A", list(range(24)), 10)
    df["pm10"] = 200.0
    df.loc[df.index[-atraso:], "pm10"] = NAN
    assert gec.condiciones_24h(df).loc["A", "cond"] == cond



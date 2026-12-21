import pandas as pd

from src.datos import viento


def _comunas(*filas):
    return pd.DataFrame(filas, columns=["lat", "lon", "ws", "wd"])


def test_el_rumbo_es_hacia_donde_va_el_viento():
    sur, oeste = viento.vectores(_comunas((-33.4, -70.6, 10.0, 180.0), (-34.0, -71.0, 5.04, 270.0)))
    assert sur == [-70.6, -33.4, 10.0, 0]
    assert oeste == [-71.0, -34.0, 5.0, 90]


def test_sin_pronostico_no_hay_viento():
    assert viento.vectores(pd.DataFrame(columns=["comuna", "lat", "lon"])) == []
    assert viento.vectores(_comunas((-33.4, -70.6, None, None))) == []

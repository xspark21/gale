from datetime import timedelta

import pytest

from src.datos.geo import comuna_en
from src.dominio import comuna, estacion
from tests.conftest import RM


def test_la_red_marca_al_dia_y_sin_datos(con_datos):
    red = estacion.red().set_index("estacion")
    assert red.loc["Parque O'Higgins", "estado"] == "al día"
    assert red.loc["Quilpué", "estado"] == "sin datos" and red.loc["Quilpué", "atraso_h"] == pytest.approx(30)


def test_la_transmision_cuenta_las_horas_recibidas(con_datos):
    t = estacion.transmision("Las Condes")
    assert t.comuna == "Las Condes" and t.region == RM and t.estado == "al día"
    assert len(t.horas) == estacion.HORAS and sum(t.tiras["pm25"]) == 24 and sum(t.tiras["o3"]) == 24
    assert "no2" not in t.tiras
    assert estacion.transmision("Estación inventada") is None


def test_hace_redondea_a_minutos_horas_y_dias(monkeypatch):
    ahora = estacion.a_local(estacion.pd.Timestamp("2026-12-20 18:00"))
    monkeypatch.setattr(estacion, "ahora_local", lambda: ahora)
    assert estacion.hace(ahora - timedelta(minutes=7)) == "hace 7 min"
    assert estacion.hace(ahora - timedelta(hours=5, minutes=26)) == "hace 5 h 26 min"
    assert estacion.hace(ahora - timedelta(hours=3)) == "hace 3 h"
    assert estacion.hace(ahora - timedelta(days=2)) == "hace 2 d"
    assert estacion.hace(None) == "sin datos"


def test_el_punto_cae_en_su_comuna():
    lc = comuna.buscar("Las Condes")
    assert comuna_en(lc.lat, lc.lon) == "las condes"
    assert comuna_en(-33.0, -75.0) is None


def test_las_regiones_del_mapa_incluyen_las_sin_estaciones(con_datos):
    ids = [i for i, _ in comuna.regiones_mapa()]
    assert ids[0] == "Arica y Parinacota" and RM in ids

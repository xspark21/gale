import socket

import numpy as np
import pandas as pd
import pytest

from src.datos import almacen, observaciones, pronostico, relieve, series
from src.datos.geo import comunas, normalizar
from src.dominio import comuna, estacion
from src.dominio.clima_comunal import hora_actual
from src.dominio.hora import TZ_LOCAL

RM = "Región Metropolitana de Santiago"
VALPO = "Región de Valparaíso"
FIN = pd.Timestamp.now(TZ_LOCAL).floor("h")

ESTACIONES = [
    (1, "Parque O'Higgins", "Santiago", RM, -33.46, -70.66, 30.0, FIN),
    (2, "Las Condes", "Las Condes", RM, -33.38, -70.52, 12.0, FIN),
    (3, "Viña del Mar", "Viña del Mar", VALPO, -33.02, -71.55, 8.0, FIN),
    (4, "Quilpué", "Quilpué", VALPO, -33.05, -71.44, 20.0, FIN - pd.Timedelta(hours=30)),
]


def _filas(key, nombre, comuna, region, lat, lon, pm25, fin):
    horas = pd.date_range(end=fin, periods=60, freq="h")
    n = len(horas)
    return pd.DataFrame({
        "key": key, "estacion": nombre, "comuna": comuna, "region": region, "lat": lat, "lon": lon,
        "hora": horas, "pm10": pm25 * 2, "pm25": pm25, "o3": 40.0 if key == 2 else np.nan,
        "T": np.linspace(10, 20, n), "RH": 60.0, "ws": 2.0, "wd": 180.0, "precip": 0.0, "pres": 1013.0,
    })


def _limpiar_caches():
    series._observaciones.cache_clear()
    series._catalogo.cache_clear()
    estacion._crudas.cache_clear()
    estacion._mp10.cache_clear()
    comuna._estaciones.cache_clear()
    comuna._estaciones_dia.cache_clear()


@pytest.fixture(autouse=True)
def sin_red(monkeypatch):
    def conectar(*a, **_):
        raise AssertionError(f"una prueba quiso salir a internet: {a[1:]}")
    monkeypatch.setattr(socket.socket, "connect", conectar)


@pytest.fixture(autouse=True)
def sin_bases_reales(tmp_path, monkeypatch):
    monkeypatch.setattr(pronostico, "PRONOSTICO_DB", tmp_path / "sin-pronostico.sqlite3")
    monkeypatch.setattr(observaciones, "OBS_DB", tmp_path / "sin-observaciones.sqlite3")
    monkeypatch.setattr(almacen, "BITACORA_DB", tmp_path / "sin-bitacora.sqlite3")


@pytest.fixture
def con_datos(tmp_path, monkeypatch):
    ruta = tmp_path / "observaciones.sqlite3"
    monkeypatch.setattr(observaciones, "OBS_DB", ruta)
    observaciones.guardar(pd.concat([_filas(*e) for e in ESTACIONES]))
    _limpiar_caches()
    yield ruta
    _limpiar_caches()


@pytest.fixture
def sin_datos(tmp_path, monkeypatch):
    monkeypatch.setattr(observaciones, "OBS_DB", tmp_path / "no-existe.sqlite3")
    _limpiar_caches()


@pytest.fixture
def con_pronostico(tmp_path, monkeypatch):
    monkeypatch.setattr(pronostico, "PRONOSTICO_DB", tmp_path / "pronostico.sqlite3")
    horas = pd.date_range(hora_actual().normalize() - pd.Timedelta(days=1), periods=96, freq="h")
    pm25 = {"Santiago": 20.0, "Las Condes": 10.0, "Viña del Mar": 60.0, "Arica": 8.0}
    df = pd.concat([pd.DataFrame({
        "comuna": comuna, "hora": horas, "T": np.r_[np.full(24, 12.0), np.linspace(10, 25, 72)] + i, "RH": 50.0, "precip": 0.0,
        "prob_lluvia": 10.0, "ws": 8.0, "wd": 200.0, "codigo": 2,
        "pm25": pm, "pm10": pm * 1.5, "o3": 30.0, "no2": 5.0,
    }) for i, (comuna, pm) in enumerate(pm25.items())])
    pronostico.guardar_clima(df)
    pronostico.guardar_estaciones(pd.concat([pd.DataFrame({"key": str(k), "hora": horas, "T": 20.0 + k, "RH": 40.0 + k}) for k, *_ in ESTACIONES]))
    pronostico.guardar_aire(df)
    return pronostico.ruta()


@pytest.fixture
def con_rejilla(con_pronostico):
    """Una temperatura que solo depende de la altura: 20° al nivel del mar y 6° menos por km. También en las comunas."""
    p = relieve.puntos()
    t = 20 - 6 * p["z"] / 1000
    pronostico.guardar_rejilla(pd.DataFrame({"punto": p["punto"], "hora": hora_actual(), "T": t}))
    por_clave = dict(zip(p["punto"], t))
    # las islas del Pacífico no están en el relieve
    filas = [(c.nombre, por_clave.get(normalizar(c.nombre), 18.0)) for c in comunas()]
    pronostico.guardar_clima(pd.DataFrame(filas, columns=["comuna", "T"]).assign(hora=hora_actual()))

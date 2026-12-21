import pandas as pd
import pytest

from src.datos import observaciones, series
from src.dominio import condicion
from tests.conftest import FIN, RM, VALPO


def test_importar_no_lee_la_base(sin_datos):
    assert not series.hay_datos()
    with pytest.raises(FileNotFoundError):
        series.observaciones()


def test_region_y_estacion_por_defecto(con_datos):
    assert series.regiones() == [RM, VALPO]
    assert series.region_por_defecto() == RM
    assert series.default_station_for(VALPO) == "Viña del Mar"
    assert series.default_station_for("Región inexistente") == "Parque O'Higgins"


def test_estacion_sin_mp25_reciente_no_se_muestra(con_datos):
    assert "Quilpué" not in set(series.observaciones()["estacion"])


def test_ventana_de_48_horas(con_datos):
    df = series.current_data(RM)
    assert df["timestamp"].max() == FIN
    assert df["timestamp"].min() == FIN - pd.Timedelta(hours=series.SERIES_HOURS - 1)


def test_region_desconocida_cae_en_la_por_defecto(con_datos):
    assert set(series.current_data("Otra")["region"]) == {RM}


def test_serie_de_usa_la_estacion_por_defecto_si_no_existe(con_datos):
    estacion, serie = series.serie_de(series.current_data(RM), "Viña del Mar", RM)
    assert estacion == "Parque O'Higgins"
    assert set(serie["estacion"]) == {estacion}


def test_ultima_fila_por_estacion(con_datos):
    latest = series.latest_rows(series.current_data(RM))
    assert len(latest) == 2
    assert (latest["timestamp"] == FIN).all()


def test_guardar_datos_nuevos_invalida_la_cache(con_datos):
    antes = series.data_key()
    assert series.latest_rows(series.current_data(RM)).set_index("estacion").loc["Las Condes", "pm25"] == 12.0
    observaciones.guardar(pd.DataFrame({"key": ["2"], "hora": [FIN], "estacion": ["Las Condes"], "region": [RM],
                                        "lat": [-33.38], "lon": [-70.52], "pm25": [99.0], "pm10": [24.0]}))
    assert series.data_key() != antes
    assert series.latest_rows(series.current_data(RM)).set_index("estacion").loc["Las Condes", "pm25"] == 99.0


def test_la_meteorologia_vieja_no_pasa_por_actual(con_datos):
    horas = pd.date_range(FIN + pd.Timedelta(hours=1), periods=8, freq="h")
    observaciones.guardar(pd.DataFrame({"key": "2", "hora": horas, "estacion": "Las Condes", "region": RM,
                                        "lat": -33.38, "lon": -70.52, "pm25": 12.0, "pm10": 24.0}))
    serie = series.current_data(RM).set_index("estacion").loc["Las Condes"].set_index("timestamp")["temp"]
    assert serie[horas[:3]].notna().all() and serie[horas[3:]].isna().all()
    assert condicion.condicion_de_region(RM, "Las Condes").pm25 == pytest.approx(12.0)


def test_condicion_de_region(con_datos):
    dia = condicion.condicion_de_region(RM, "Las Condes")
    assert dia.estacion == "Las Condes"
    assert dia.pm25 == pytest.approx(12.0)
    assert dia.n_horas == 24


def test_gases_recientes_marca_las_estaciones_sin_ozono(con_datos):
    from src.dominio import gases
    g = gases.recientes(series.current_data(RM)).set_index("estacion")
    assert g.loc["Las Condes", "o3"] == 40.0 and pd.isna(g.loc["Parque O'Higgins", "o3"])

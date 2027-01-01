import pandas as pd
import pytest

from src.datos import observaciones, series
from src.dominio import comuna, estacion, gases, gec
from src.dominio.aire_lugar import aire_en
from src.dominio.hora import TZ_SINCA
from tests.conftest import FIN, RM, VALPO


def test_importar_no_lee_la_base(sin_datos):
    assert not series.hay_datos()
    with pytest.raises(FileNotFoundError):
        series.observaciones()


def test_region_y_estacion_por_defecto(con_datos):
    assert series.regiones() == [RM, VALPO]
    assert series.region_por_defecto() == RM
    assert series.default_station_for(VALPO) == "Viña del Mar"
    assert series.default_station_for("Región inexistente") is None


def test_estacion_sin_mp25_reciente_no_se_muestra(con_datos):
    assert "Quilpué" not in set(series.observaciones()["estacion"])


def test_ventana_de_48_horas(con_datos):
    df = series.current_data(RM)
    assert df["timestamp"].max() == FIN
    assert df["timestamp"].min() == FIN - pd.Timedelta(hours=series.SERIES_HOURS - 1)


def test_una_region_sin_mediciones_no_toma_las_de_otra(con_datos):
    assert series.current_data("Otra").empty and series.current_data(None).empty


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
    assert comuna.estado("Las Condes").dia.pm25 == pytest.approx(12.0)


def test_el_dia_sale_de_la_estacion_elegida(con_datos):
    dia = comuna.estado("Las Condes").dia
    assert dia.estacion == "Las Condes"
    assert dia.pm25 == pytest.approx(12.0)


def test_gases_recientes_marca_las_estaciones_sin_ozono(con_datos):
    g = gases.recientes(series.current_data(RM)).set_index("estacion")
    assert g.loc["Las Condes", "o3"] == 40.0 and pd.isna(g.loc["Parque O'Higgins", "o3"])


def _agregar(horas, **valores):
    observaciones.guardar(pd.DataFrame({"key": "2", "hora": horas, "estacion": "Las Condes", "comuna": "Las Condes", "region": RM,
                                        "lat": -33.38, "lon": -70.52, "pm25": None, "pm10": None} | valores))


def test_un_mp10_mas_nuevo_que_el_mp25_decide_en_toda_la_app(con_datos, con_pronostico):
    _agregar([FIN + pd.Timedelta(hours=1)], pm10=350.0, o3=120.0)
    e = comuna.estado("Las Condes")
    assert (e.dia.pm25, e.dia.pm10, e.dia.clas.condicion) == (12.0, 350.0, "Emergencia")
    assert e.dia.medido == FIN + pd.Timedelta(hours=1)
    assert e.o3 == 50.0  # siete horas con 40 y la última con 120
    mapa = comuna.aire_comunas(RM).set_index("comuna")
    assert (mapa.loc["Las Condes", "cond"], mapa.loc["Las Condes", "pm10_24"]) == ("Emergencia", 350.0)
    assert aire_en((-33.38, -70.52))["condicion"] == "Emergencia"


@pytest.mark.parametrize(("horas", "elegida"), [(6, "Las Condes"), (7, "Parque O'Higgins")])
def test_sin_mp25_en_las_ultimas_6_horas_se_usa_otra_estacion(con_datos, horas, elegida):
    _agregar(pd.date_range(FIN + pd.Timedelta(hours=1), periods=horas, freq="h"), pm10=20.0)
    assert comuna.estado("Las Condes").dia.estacion == elegida


def test_los_gases_mas_nuevos_no_envejecen_el_mp(con_datos):
    _agregar(pd.date_range(FIN + pd.Timedelta(hours=1), periods=8, freq="h"), o3=30.0)
    dia = comuna.estado("Las Condes").dia
    assert (dia.estacion, dia.medido) == ("Las Condes", FIN)


def test_al_atrasar_el_reloj_vale_la_segunda_de_las_dos_23(sin_datos):
    # el sábado 3 de abril de 2027 las 22:00 y las 23:00 de SINCA son, las dos, las 23:00 de Chile
    horas = pd.date_range("2027-04-03 18:00", "2027-04-03 23:00", freq="h", tz=TZ_SINCA)
    _agregar(horas, pm25=[10.0] * 5 + [180.0], pm10=[200.0] + [None] * 5)
    df = series.observaciones()
    assert series.latest_rows(df)["pm25"].tolist() == [180.0]
    assert observaciones.promedios_dia(horas[0].date(), 18)["pm25_24"].tolist() == [180.0]
    t = estacion.transmision("Las Condes")
    assert len(t.horas) == 24 and sum(t.tiras["pm25"]) == 6 and t.ultimo.timestamp() == horas[-1].timestamp()
    assert estacion.red()["horas"].tolist() == [6]


@pytest.mark.parametrize(("desde", "vale"), [("2027-04-03 18:00", True), ("2027-04-03 17:00", False)])
def test_las_6_horas_son_transcurridas_aunque_cambie_el_reloj(sin_datos, desde, vale):
    # de las 18:00 a las 24:00 de SINCA pasan 6 h; en la hora de Chile, de las 19:00 a las 0:00, parecen 5
    _agregar(pd.to_datetime([desde, "2027-04-04 00:00"]).tz_localize(TZ_SINCA), pm25=[10.0, 10.0], pm10=[200.0, None])
    assert (gec.condiciones_24h(series.observaciones())["cond"].item() == "Alerta") is vale


def test_una_base_sin_ningun_dato_de_clima_se_puede_leer(sin_datos):
    _agregar([FIN], pm25=10.0)
    assert series.observaciones()["temp"].isna().all() and comuna.estado("Las Condes").dia.pm25 == 10.0

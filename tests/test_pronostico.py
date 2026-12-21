import pandas as pd

from src.datos import pronostico
from src.dominio import clima_comunal
from tests.conftest import RM, VALPO


def test_sin_base_no_hay_descarga_previa(tmp_path, monkeypatch):
    monkeypatch.setattr(pronostico, "PRONOSTICO_DB", tmp_path / "no.sqlite3")
    assert pronostico.descargado_hace() is None
    assert clima_comunal.ahora(RM).empty


def test_ahora_filtra_por_region_aunque_el_nombre_difiera(con_pronostico):
    assert set(clima_comunal.ahora(RM)["comuna"]) == {"Santiago", "Las Condes"}
    assert set(clima_comunal.ahora(VALPO)["comuna"]) == {"Viña del Mar"}
    assert set(clima_comunal.ahora("Región del Biobío")["comuna"]) == set()
    assert len(clima_comunal.comunas_de("Región del Biobío")) == 33


def test_guardar_reemplaza_y_borra_lo_anterior(con_pronostico):
    v = pronostico.version()
    hora = clima_comunal.hora_actual() + pd.Timedelta(days=1)
    pronostico.guardar_clima(pd.DataFrame({"comuna": ["Santiago"], "hora": [hora], "T": [30.0]}))
    assert pronostico.version() == v + 1
    assert pronostico.descargado_hace() < 5
    assert clima_comunal.ahora(RM).empty
    assert pronostico.de_comuna("Santiago", hora)["T"].iloc[0] == 30.0


def test_dias_resume_y_descarta_dias_incompletos(con_pronostico):
    d = clima_comunal.dias("Santiago")
    assert len(d) == 3
    assert d.iloc[0]["tmin"] == 10.0 and d.iloc[0]["cielo"] == "Parcialmente nublado"


def test_se_descargan_mas_dias_de_los_que_se_muestran(con_pronostico):
    manana = clima_comunal.hora_actual().normalize() + pd.Timedelta(days=3)
    pronostico.guardar_clima(pd.DataFrame({"comuna": "Santiago", "T": 20.0, "codigo": 0, "precip": 0.0,
                                           "hora": pd.date_range(clima_comunal.hora_actual().normalize(), periods=96, freq="h")}))
    assert len(clima_comunal.dias("Santiago")) == 3
    assert clima_comunal.horas("Santiago")["hora"].max() < manana


def test_clima_y_aire_se_renuevan_por_separado(con_pronostico):
    hora = clima_comunal.hora_actual()
    fila = pd.DataFrame({"comuna": ["Santiago"], "hora": [hora]})
    pronostico.guardar_clima(fila.assign(T=5.0))
    assert pronostico.en_hora(hora).set_index("comuna").loc["Santiago", ["T", "pm25"]].tolist() == [5.0, 20.0]
    pronostico.guardar_aire(fila.assign(pm25=44.0))
    assert pronostico.en_hora(hora).set_index("comuna").loc["Santiago", ["T", "pm25"]].tolist() == [5.0, 44.0]


def test_el_aire_no_crea_horas_sin_clima(con_pronostico):
    lejos = clima_comunal.hora_actual() + pd.Timedelta(days=9)
    antes = pronostico.descargado("aire")
    assert pronostico.guardar_aire(pd.DataFrame({"comuna": ["Santiago"], "hora": [lejos], "pm25": [9.0]})) == 0
    assert pronostico.en_hora(lejos).empty and pronostico.descargado("aire") == antes


def test_cielo_wmo():
    assert [clima_comunal.cielo_wmo(c) for c in (0, 2, 3, 61, 73)] == [
        "Despejado", "Parcialmente nublado", "Nublado", "Lluvia", "Nieve"]


def test_el_aire_estimado_sale_del_modelo_por_dia_y_en_24_h(con_pronostico):
    dias = clima_comunal.dias("Viña del Mar")
    assert (dias["aire"] == "Regular").all()
    assert clima_comunal.aire_24h("Las Condes")["cond"] == "Bueno"
    assert clima_comunal.aire_24h("Putre") is None


def test_una_base_vieja_gana_las_columnas_de_aire(tmp_path, monkeypatch):
    import sqlite3
    ruta = tmp_path / "vieja.sqlite3"
    with sqlite3.connect(ruta) as con:
        con.execute("CREATE TABLE pronostico (comuna TEXT, hora TEXT, T REAL, PRIMARY KEY (comuna, hora)) WITHOUT ROWID")
    monkeypatch.setattr(pronostico, "PRONOSTICO_DB", ruta)
    with pronostico._conectar() as con:
        columnas = {r[1] for r in con.execute("PRAGMA table_info(pronostico)")}
    assert set(pronostico.AIRE) <= columnas

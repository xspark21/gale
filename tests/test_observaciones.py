import pandas as pd
import pytest

from src.datos import observaciones
from src.datos.sqlite import abrir
from src.dominio.hora import TZ_LOCAL, TZ_SINCA

H = pd.Timestamp("2026-12-01 10:00", tz=TZ_LOCAL)


@pytest.fixture(autouse=True)
def base(tmp_path, monkeypatch):
    ruta = tmp_path / "real" / "observaciones.sqlite3"
    monkeypatch.setattr(observaciones, "OBS_DB", ruta)
    return ruta


def _df(key, horas, pm25=10.0):
    return pd.DataFrame({"key": key, "hora": horas, "estacion": f"E{key}", "region": "RM", "pm25": pm25, "pm10": 20.0})


def test_guardar_es_idempotente_y_reemplaza():
    m = observaciones.guardar(pd.concat([_df("1", [H]), _df("2", [H])]))
    assert m["filas_nuevas"] == 2 and m["estaciones_activas"] == 2
    m = observaciones.guardar(pd.concat([_df("1", [H, H + pd.Timedelta(hours=1)], pm25=11.0)]))
    assert m["filas_nuevas"] == 1 and m["filas_total"] == 3
    assert m["estaciones_caidas"] == ["2"]
    df = observaciones.antes_del_ultimo_mp25(24)
    assert df.loc[(df["key"] == "1") & (df["hora"] == H), "pm25"].item() == 11.0


def test_la_version_sube_con_cada_guardado():
    v = observaciones.version()
    observaciones.guardar(_df("1", [H]))
    assert observaciones.version() == v + 1


def test_lee_solo_la_ventana_pedida():
    horas = pd.date_range(end=H, periods=100, freq="h")
    observaciones.guardar(_df("1", horas))
    df = observaciones.antes_del_ultimo_mp25(72)
    assert len(df) == 72 and df["hora"].min() == H - pd.Timedelta(hours=71)
    assert observaciones.ultima_hora() == H


def test_migra_el_csv_una_vez(base):
    base.parent.mkdir(parents=True)
    csv = base.with_suffix(".csv")
    _df("E04", ["2026-12-01 10:00", "2026-12-01 11:00"]).assign(hsin=0.5, blh=100).to_csv(csv, index=False)
    assert observaciones.existe()
    # el CSV trae la hora de SINCA
    assert observaciones.antes_del_ultimo_mp25(24)["hora"].tolist() == [H + pd.Timedelta(hours=1), H + pd.Timedelta(hours=2)]
    assert not csv.exists() and csv.with_suffix(".csv.migrado").exists()


def test_sin_base_no_existe():
    assert not observaciones.existe()


def test_corrige_una_vez_el_desfase_de_una_base_antigua(base):
    with abrir(base) as con:
        con.executescript(observaciones.ESQUEMA)
        observaciones._insertar(con, pd.concat([_df("1", [H], pm25=14.0), _df("2", [H], pm25=0.0)]))
        con.commit()
    observaciones.guardar(_df("3", [H + pd.Timedelta(hours=1)], pm25=14.0))
    df = observaciones.antes_del_ultimo_mp25(24).set_index("key")
    assert df.loc["1", "pm25"] == 4.0 and pd.isna(df.loc["2", "pm25"]) and df.loc["3", "pm25"] == 14.0
    assert df.loc["1", "pm10"] == 10.0


def test_agrega_o3_y_no2_a_una_base_sin_esas_columnas(base):
    with abrir(base) as con:
        con.executescript(observaciones.ESQUEMA.replace("    o3 REAL,\n    no2 REAL,\n", ""))
        con.execute("INSERT INTO meta VALUES ('desfase_sinca', 1)")
        con.commit()
    observaciones.guardar(_df("1", [H]).assign(o3=30.0))
    assert observaciones.antes_del_ultimo_mp25(24)["o3"].tolist() == [30.0]


@pytest.mark.parametrize(("sinca", "chile"), [("2026-12-31 22:00", "2026-12-31 23:00"), ("2026-07-01 22:00", "2026-07-01 22:00")])
def test_la_hora_de_sinca_se_lee_en_hora_de_chile(sinca, chile):
    observaciones.guardar(_df("1", [pd.Timestamp(sinca, tz=TZ_SINCA)]))
    assert observaciones.antes_del_ultimo_mp25(24)["hora"].tolist() == [pd.Timestamp(chile, tz=TZ_LOCAL)]
    assert observaciones.ultima_hora() == pd.Timestamp(chile, tz=TZ_LOCAL)


def test_al_atrasar_el_reloj_no_se_pierde_ninguna_medicion():
    # el sábado 3 de abril de 2027 a las 24:00 vuelven a ser las 23:00
    horas = pd.date_range("2027-04-03 20:00", periods=6, freq="h", tz=TZ_SINCA)
    observaciones.guardar(pd.concat([_df("1", [h], pm25=float(i)) for i, h in enumerate(horas)]))
    df = observaciones.antes_del_ultimo_mp25(24)
    assert df["pm25"].tolist() == [0, 1, 2, 3, 4, 5]
    assert [h.hour for h in df["hora"]] == [21, 22, 23, 23, 0, 1]
    assert df["hora"].is_unique and df["hora"].is_monotonic_increasing


def test_la_medianoche_que_no_existe_no_rompe_el_dia():
    # el domingo 6 de septiembre de 2026 empezó a la 1:00
    observaciones.guardar(_df("1", pd.date_range("2026-09-06 00:00", periods=23, freq="h", tz=TZ_SINCA)).assign(lat=-33.0, lon=-70.0))
    assert observaciones.promedios_dia(pd.Timestamp("2026-09-06").date(), 18)["pm25_24"].tolist() == [10.0]
    assert observaciones.promedios_dia(pd.Timestamp("2026-09-05").date(), 18).empty


@pytest.mark.parametrize(("ultima", "vale"), [
    ("2026-09-06 17:00", False), ("2026-09-06 18:00", True),  # empezó a la 1:00
    ("2026-09-05 16:00", False), ("2026-09-05 17:00", True),
    ("2027-04-03 16:00", False), ("2027-04-03 17:00", True)])  # este tuvo 25 horas
def test_la_media_del_dia_incluye_18_horas_reales(ultima, vale):
    ultima = pd.Timestamp(ultima, tz=TZ_LOCAL)
    observaciones.guardar(_df("1", [ultima]).assign(lat=-33.0, lon=-70.0))
    assert len(observaciones.promedios_dia(ultima.date(), 18)) == int(vale)


@pytest.mark.parametrize(("horas", "esperada"), [
    (["2026-12-20 10:00", "2026-12-20 11:00", "2026-12-20 12:00"], [21.0, 22.0, None]),
    (["2026-07-01 10:00", "2026-07-01 11:00", "2026-07-01 12:00"], [20.0, 21.0, 22.0])])
def test_alinea_una_vez_la_meteorologia_de_una_base_antigua(base, horas, esperada):
    with abrir(base) as con:
        con.executescript(observaciones.ESQUEMA)
        con.execute("INSERT INTO meta VALUES ('desfase_sinca', 1)")
        con.executemany("INSERT INTO observaciones (key, hora, estacion, region, pm25, T) VALUES ('1', ?, 'E1', 'RM', ?, ?)",
                        [(f"{h}:00", i, 20.0 + i) for i, h in enumerate(horas)])
        con.commit()
    for _ in range(2):
        df = observaciones.antes_del_ultimo_mp25(24)
        observaciones._preparadas.clear()
        assert [None if pd.isna(t) else t for t in df["T"]] == esperada and df["pm25"].tolist() == [0, 1, 2]

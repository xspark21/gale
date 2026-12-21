import pandas as pd
import pytest

from src.datos import observaciones

H = pd.Timestamp("2026-12-01 10:00")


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
    _df("E04", [H, H + pd.Timedelta(hours=1)]).assign(hsin=0.5, blh=100).to_csv(csv, index=False)
    assert observaciones.existe()
    assert len(observaciones.antes_del_ultimo_mp25(24)) == 2
    assert not csv.exists() and csv.with_suffix(".csv.migrado").exists()


def test_sin_base_no_existe():
    assert not observaciones.existe()


def test_corrige_una_vez_el_desfase_de_una_base_antigua(base):
    from src.datos.sqlite import abrir
    with abrir(base) as con:
        con.executescript(observaciones.ESQUEMA)
        observaciones._insertar(con, pd.concat([_df("1", [H], pm25=14.0), _df("2", [H], pm25=0.0)]))
        con.commit()
    observaciones.guardar(_df("3", [H + pd.Timedelta(hours=1)], pm25=14.0))
    df = observaciones.antes_del_ultimo_mp25(24).set_index("key")
    assert df.loc["1", "pm25"] == 4.0 and pd.isna(df.loc["2", "pm25"]) and df.loc["3", "pm25"] == 14.0
    assert df.loc["1", "pm10"] == 10.0


def test_agrega_o3_y_no2_a_una_base_sin_esas_columnas(base):
    from src.datos.sqlite import abrir
    with abrir(base) as con:
        con.executescript(observaciones.ESQUEMA.replace("    o3 REAL,\n    no2 REAL,\n", ""))
        con.execute("INSERT INTO meta VALUES ('desfase_sinca', 1)")
        con.commit()
    observaciones.guardar(_df("1", [H]).assign(o3=30.0))
    assert observaciones.antes_del_ultimo_mp25(24)["o3"].tolist() == [30.0]

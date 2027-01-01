import io
import json
import urllib.error
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from scripts import datos, salud
from src.datos import observaciones, pronostico
from src.dominio.hora import TZ_LOCAL, ahora_local

SINCA = [{
    "key": "1", "nombre": "Parque O'Higgins", "comuna": "Santiago", "region": "RM", "latitud": -33.46, "longitud": -70.66,
    "realtime": [
        {"code": "PM25", "info": {"rows": [{"c": [{"v": "2026-12-01 10:00"}, {"v": 20}]},
                                           {"c": [{"v": "2026-12-01 11:00"}, {"v": None}]},
                                           {"c": [{"v": "2026-12-01 12:00"}, {"v": 0}]}]}},
        {"code": "PM10", "info": {"rows": [{"c": [{"v": "2026-12-01 10:00"}, {"v": 40}]},
                                           {"c": [{"v": "2026-12-01 12:00"}, {"v": 31}]}]}},
        {"code": "0008", "info": {"rows": [{"c": [{"v": "2026-12-01 10:00"}, {"v": 45}]}]}},
        {"code": "0001", "info": {"rows": [{"c": [{"v": "2026-12-01 10:00"}, {"v": 15}]}]}},
    ],
}]


def test_sinca_a_df_quita_el_desfase_y_el_cero_es_faltante():
    df = datos.sinca_a_df(SINCA).set_index("hora")
    assert df["pm10"].tolist() == [30.0, 21.0]
    assert df["pm25"].iloc[0] == 10.0 and pd.isna(df["pm25"].iloc[1])
    assert df["o3"].iloc[0] == 35.0 and df["no2"].isna().all() and "0001" not in df


def test_reintenta_y_luego_se_rinde(monkeypatch):
    monkeypatch.setattr(datos.time, "sleep", lambda s: None)
    intentos = []

    def falla():
        intentos.append(1)
        raise OSError("sin red")

    with pytest.raises(OSError):
        datos.con_reintentos("x", falla)
    assert len(intentos) == datos.INTENTOS


def _sin_cupo(motivo, espera):
    def responde(url, timeout):
        cuerpo = io.BytesIO(json.dumps({"error": True, "reason": motivo}).encode())
        raise urllib.error.HTTPError(url, 429, "Too Many Requests", {"Retry-After": str(espera)}, cuerpo)
    return responde


@pytest.mark.parametrize("motivo, espera, pausas", [
    ("Daily API request limit exceeded.", 23348, []),
    ("Minutely API request limit exceeded.", 40, [40, 40]),
])
def test_solo_espera_el_cupo_que_se_libera_pronto(monkeypatch, motivo, espera, pausas):
    dormido = []
    monkeypatch.setattr(datos.time, "sleep", dormido.append)
    monkeypatch.setattr(datos.urllib.request, "urlopen", _sin_cupo(motivo, espera))
    with pytest.raises(datos.SinCupo, match=motivo):
        datos.con_reintentos("x", datos._open_meteo, [-33.4], [-70.6])
    assert dormido == pausas


@pytest.fixture
def estado(tmp_path, monkeypatch):
    jsonl = tmp_path / "descargas.jsonl"
    monkeypatch.setattr(observaciones, "OBS_DB", tmp_path / "obs.sqlite3")
    monkeypatch.setattr(pronostico, "PRONOSTICO_DB", tmp_path / "pronostico.sqlite3")
    fila = pd.DataFrame({"comuna": ["Santiago"], "hora": [pd.Timestamp("2026-12-01")], "T": [20.0], "pm25": [8.0]})
    pronostico.guardar_clima(fila)
    pronostico.guardar_aire(fila)
    pronostico.guardar_rejilla(fila.rename(columns={"comuna": "punto"}))
    monkeypatch.setattr(datos, "DESCARGAS_JSONL", jsonl)
    monkeypatch.setattr(salud, "DESCARGAS_JSONL", jsonl)
    return jsonl


def _medicion(hace_h: float) -> pd.DataFrame:
    return pd.DataFrame({"key": ["1"], "hora": [ahora_local().replace(tzinfo=None) - timedelta(hours=hace_h)],
                         "estacion": ["A"], "region": ["RM"], "pm25": [10.0], "pm10": [20.0]})


def _corrida(jsonl, ok=True, hace_h=0.5):
    fin = (datetime.now(timezone.utc) - timedelta(hours=hace_h)).isoformat()
    with jsonl.open("a") as f:
        f.write(json.dumps({"ok": ok, "fin": fin, "error": None if ok else "HTTPError"}) + "\n")


def test_salud_sin_base(estado):
    _corrida(estado)
    assert len(salud.problemas(6, 3)) == 1


def test_salud_ok_con_datos_frescos(estado):
    observaciones.guardar(_medicion(1))
    _corrida(estado)
    assert salud.problemas(6, 3) == []


def test_salud_detecta_datos_viejos_y_descarga_fallida(estado):
    observaciones.guardar(_medicion(10))
    _corrida(estado, hace_h=5)
    _corrida(estado, ok=False)
    p = salud.problemas(6, 3)
    assert len(p) == 3


def test_salud_avisa_si_el_pronostico_esta_viejo(estado, monkeypatch):
    observaciones.guardar(_medicion(1))
    _corrida(estado)
    ahora = datos.time.time()
    monkeypatch.setattr(pronostico.time, "time", lambda: ahora + 13 * 3600)
    assert [p[:14] for p in salud.problemas(6, 3)] == ["El pronóstico ", "La temperatura"]
    monkeypatch.setattr(pronostico.time, "time", lambda: ahora + 25 * 3600)
    assert len(salud.problemas(6, 3)) == 3


def _utc(dia, hora, minuto=0):
    return datetime(2026, 12, dia, hora, minuto, tzinfo=timezone.utc).timestamp()


@pytest.fixture
def pedidos(estado, monkeypatch):
    hechos = []

    def pide(fuente, df):
        return lambda *_: hechos.append(fuente) or df
    fila = pd.DataFrame({"comuna": ["Santiago"], "hora": [pd.Timestamp("2026-12-02")], "T": [21.0], "pm25": [9.0]})
    monkeypatch.setattr(datos, "clima_comunas", pide("clima", fila))
    monkeypatch.setattr(datos, "aire_comunas", pide("aire", fila))
    monkeypatch.setattr(datos, "clima_rejilla", pide("rejilla", fila.rename(columns={"comuna": "punto"})))
    return hechos


def _a_las(monkeypatch, momento):
    monkeypatch.setattr(datos.time, "time", lambda: momento)


def test_cada_fuente_se_pide_una_vez_por_turno(pedidos, monkeypatch):
    por_hora = {}
    for h in range(24, 48):
        _a_las(monkeypatch, _utc(20 + h // 24, h % 24, 35))
        pedidos.clear()
        datos._pronostico({}, forzar=h == 24)
        por_hora[h - 24] = list(pedidos)
    assert {h: p for h, p in por_hora.items() if p and h} == {
        1: ["clima", "aire", "rejilla"], 7: ["clima", "rejilla"], 13: ["clima", "aire", "rejilla"], 19: ["clima", "rejilla"]}


def test_el_aire_espera_a_que_el_clima_este_vigente(pedidos, monkeypatch):
    _a_las(monkeypatch, _utc(21, 0))
    datos._pronostico({}, forzar=True)
    pedidos.clear()
    monkeypatch.setattr(datos, "clima_comunas", lambda: (_ for _ in ()).throw(datos.SinCupo("Daily", 9999)))
    _a_las(monkeypatch, _utc(21, 14))
    metricas = {}
    datos._pronostico(metricas)
    assert pedidos == ["rejilla"] and "SinCupo" in metricas["clima_error"]


def test_si_falla_el_pronostico_la_descarga_no_cae(estado, monkeypatch):
    monkeypatch.setattr(datos, "_observaciones", lambda *_: True)
    monkeypatch.setattr(datos, "_open_meteo", lambda *_, **__: (_ for _ in ()).throw(OSError("sin red")))
    monkeypatch.setattr(datos.time, "sleep", lambda s: None)
    assert datos.main(["--pronostico"]) == 0
    assert "OSError" in json.loads(estado.read_text().splitlines()[-1])["clima_error"]


def test_el_aire_del_modelo_pasa_a_ppb(monkeypatch):
    horario = {"time": ["2026-12-20T10:00"], "pm2_5": [10.0], "pm10": [20.0], "ozone": [96.0], "nitrogen_dioxide": [46.01]}
    monkeypatch.setattr(datos, "_open_meteo", lambda lats, lons, url, **_: [{"hourly": horario}] * len(lats))
    m = datos.aire_comunas()
    fila = m[m["comuna"] == "Santiago"].iloc[0]
    assert len(m) == 345 and fila["pm25"] == 10.0
    assert round(fila["o3"], 1) == 48.9 and round(fila["no2"], 2) == 24.45


def test_sin_open_meteo_usa_el_clima_descargado_y_conserva_el_anterior(estado, monkeypatch):
    # las 10:00 y las 12:00 de SINCA son las 11:00 y las 13:00 de Chile en verano: el clima de las 10:00 no les toca
    otra, *horas = pd.to_datetime(["2026-12-01 10:00", "2026-12-01 11:00", "2026-12-01 13:00"])
    monkeypatch.setattr(datos, "descargar_sinca", lambda: SINCA)
    monkeypatch.setattr(datos, "clima_estaciones", lambda _: pd.DataFrame({"key": "1", "hora": [otra, *horas], "T": [5.0, 18.0, 21.0]}))
    assert datos._observaciones({}, forzar=True)

    def sin_cupo(_):
        raise datos.SinCupo("Daily API request limit exceeded.", 23348)
    monkeypatch.setattr(datos, "clima_estaciones", sin_cupo)
    pronostico.guardar_estaciones(pd.DataFrame({"key": ["1"], "hora": horas[1:], "T": [22.0]}))
    metricas = {}
    assert datos._observaciones(metricas, forzar=True)
    assert metricas["ok"] and "SinCupo" in metricas["estaciones_error"]
    df = observaciones.antes_del_ultimo_mp25(24).set_index("hora")
    once = horas[0].tz_localize(TZ_LOCAL)
    assert df.loc[once, "T"] == 18.0 and df.loc[once, "pm25"] == 10.0
    with observaciones._conectar() as con:
        assert con.execute("SELECT T FROM observaciones WHERE hora LIKE '%12:00:00'").fetchone()[0] == 22.0

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import pytest

from src.datos import almacen
from src.dominio import aire_salidas, bitacora, interpretacion
from src.dominio.hora import hoy_local


@pytest.fixture(autouse=True)
def base(tmp_path, monkeypatch):
    ruta = tmp_path / "estado" / "bitacora.sqlite3"
    monkeypatch.setattr(almacen, "BITACORA_DB", ruta)
    return ruta


def _salida(usuario="ana", fecha="2026-12-01", lugar="Ñuñoa", **kw):
    return bitacora.agregar_registro(
        usuario, fecha, lugar, "Trote", "", duracion_min=30, pm25_ref=20, pm10_ref=40,
        condicion_ref="Bueno", fuente_aire="prueba", **kw,
    )


def test_registro_y_autenticacion():
    assert bitacora.registrar_usuario("Ana", "Ana P", "clave1")[0]
    assert not bitacora.registrar_usuario("ana", "otra", "clave2")[0]
    ok, _, ses = bitacora.autenticar_usuario("ana", "clave1")
    assert ok and ses == {"usuario": "ana", "nombre": "Ana P"}
    assert not bitacora.autenticar_usuario("ana", "mala")[0]
    assert not bitacora.autenticar_usuario("nadie", "clave1")[0]


def test_salidas_se_listan_de_la_mas_reciente_y_se_borran():
    bitacora.registrar_usuario("ana", "Ana", "clave1")
    assert _salida(fecha="2026-12-01")[0]
    assert _salida(fecha="2026-12-03", lat=-33.45, lon=-70.6)[0]
    regs = bitacora.listar_registros("ana")
    assert [r["fecha"] for r in regs] == ["2026-12-03", "2026-12-01"]
    assert regs[0]["lat"] == -33.45 and regs[1]["lat"] is None
    assert not bitacora.eliminar_registro("otro", regs[0]["id"])
    assert bitacora.eliminar_registro("ana", regs[0]["id"])
    assert len(bitacora.listar_registros("ana")) == 1


def test_salida_de_usuario_inexistente_no_se_guarda():
    ok, msg = _salida(usuario="fantasma")
    assert not ok and "sesión" in msg


def test_salidas_simultaneas_no_se_pierden():
    bitacora.registrar_usuario("ana", "Ana", "clave1")
    bitacora.registrar_usuario("beto", "Beto", "clave1")
    with ThreadPoolExecutor(8) as ex:
        resultados = list(ex.map(lambda i: _salida(usuario=("ana", "beto")[i % 2])[0], range(40)))
    assert all(resultados)
    assert len(bitacora.listar_registros("ana")) == 20
    assert len(bitacora.listar_registros("beto")) == 20


def test_migra_el_json_antiguo(base):
    bitacora.registrar_usuario("molde", "Molde", "clave1")
    with sqlite3.connect(base) as con:
        salt, hash_ = con.execute("SELECT salt, hash FROM usuarios").fetchone()
    nueva = base.with_name("otra.sqlite3")
    nueva.with_suffix(".json").write_text(json.dumps({
        "usuarios": {"ana": {"usuario": "ana", "nombre": "Ana", "salt": salt, "hash": hash_, "creado": "2026-01-01"}},
        "registros": {"ana": [{"id": "abc", "fecha": "2026-11-30", "actividad": "Trote", "comuna_lugar": "Ñuñoa",
                               "notas": "", "creado": "2026-11-30T10:00:00"}],
                      "borrado": [{"id": "zzz", "fecha": "2026-11-29", "actividad": "Trote", "comuna_lugar": "Ñuñoa",
                                   "creado": "2026-11-29T10:00:00"}]},
    }))
    almacen.BITACORA_DB = nueva
    assert bitacora.autenticar_usuario("ana", "clave1")[0]
    assert [r["id"] for r in bitacora.listar_registros("ana")] == ["abc"]
    assert not nueva.with_suffix(".json").exists()
    assert nueva.with_suffix(".json.migrado").exists()


def test_respaldo_es_una_copia_consistente(tmp_path):
    bitacora.registrar_usuario("ana", "Ana", "clave1")
    _salida()
    destino = tmp_path / "respaldo.sqlite3"
    almacen.respaldar(destino)
    with sqlite3.connect(destino) as con:
        assert con.execute("SELECT count(*) FROM salidas").fetchone()[0] == 1


def test_borrar_devuelve_la_salida_y_se_puede_deshacer():
    bitacora.registrar_usuario("ana", "Ana", "clave1")
    _salida(lat=-33.45, lon=-70.6)
    r = bitacora.listar_registros("ana")[0]
    borrada = bitacora.eliminar_registro("ana", r["id"])
    assert borrada == r and bitacora.listar_registros("ana") == []
    assert not bitacora.restaurar_registro("beto", borrada)
    assert bitacora.restaurar_registro("ana", borrada)
    assert bitacora.listar_registros("ana") == [r]


def test_fecha_futura_no_se_guarda():
    bitacora.registrar_usuario("ana", "Ana", "clave1")
    ok, msg = _salida(fecha=(hoy_local() + timedelta(days=1)).isoformat())
    assert not ok and "futura" in msg


def test_el_valle_no_descuenta_por_altura(base):
    bitacora.registrar_usuario("ana", "Ana", "clave1")
    _salida(altitud_m=500)
    assert bitacora.listar_registros("ana")[0]["pureza_relativa_pct"] == 0
    with sqlite3.connect(base) as con:
        con.execute("UPDATE salidas SET pureza_relativa_pct = 100")
    almacen._preparadas.clear()
    assert bitacora.listar_registros("ana")[0]["pureza_relativa_pct"] == 0


def test_la_salida_guarda_el_mp25_medido_sin_el_descuento_por_altura():
    bitacora.registrar_usuario("ana", "Ana", "clave1")
    _salida(altitud_m=1800)
    r = bitacora.listar_registros("ana")[0]
    assert r["pureza_relativa_pct"] > 0 and r["pm25_aire"] == 20


def test_las_bases_anteriores_ganan_la_columna_pm25_aire(base):
    base.parent.mkdir(parents=True)
    with sqlite3.connect(base) as con:
        con.executescript(almacen.ESQUEMA.replace("    pm25_aire REAL,\n", ""))
        con.execute("INSERT INTO usuarios VALUES ('ana', 'Ana', 's', 'h', '2026-12-01', NULL)")
        con.execute("INSERT INTO salidas (id, usuario, fecha, actividad, comuna_lugar, creado) "
                    "VALUES ('x', 'ana', '2026-12-01', 'Trote', 'Ñuñoa', '2026-12-01')")
    assert bitacora.listar_registros("ana")[0]["pm25_aire"] is None


def test_tu_aire_promedia_lo_medido_segun_la_duracion():
    regs = [
        {"fecha": "2026-12-02", "actividad": "Trote", "duracion_min": 30, "pm25_aire": 10.0, "condicion_aire": "Bueno"},
        {"fecha": "2026-12-05", "actividad": "Trekking", "duracion_min": 90, "pm25_aire": 40.0,
         "condicion_aire": "Regular"},
        {"fecha": "2026-12-09", "actividad": "Trote", "duracion_min": 20, "pm25_aire": None, "condicion_aire": "Bueno"},
        {"fecha": "2026-10-01", "actividad": "Caminata", "duracion_min": 60, "pm25_aire": 7.0},
    ]
    r = aire_salidas.resumen(regs, 2026, 12)
    assert (r["n"], r["con_pm25"], r["pm25"]) == (3, 2, 32.5)
    assert r["condiciones"] == [("Bueno", 2), ("Regular", 1)]
    assert r["minutos"] == [("Trekking", 90), ("Trote", 50)]
    assert [(m["mes"], m["pm25"]) for m in r["meses"][-3:]] == [(10, 7.0), (11, None), (12, 32.5)]
    assert aire_salidas.resumen(regs, 2027, 1)["meses"][-2]["pm25"] == 32.5


def test_cigarrillos_con_la_cifra_de_berkeley_earth():
    assert interpretacion.cigarrillos_dia(22) == 1
    assert interpretacion.cig_corto(44) == "≈ 2 cigarrillos al día"
    assert "22 µg/m³" in interpretacion.NOTA_EQUIVALENCIA


def test_rachas():
    hoy = date(2026, 12, 21)
    regs = [{"fecha": (hoy - timedelta(days=d)).isoformat()} for d in (1, 2, 3, 6, 7, 8, 9)]
    assert bitacora.racha_actual(regs, hoy) == 3
    assert bitacora.racha_actual(regs + [{"fecha": hoy.isoformat()}], hoy) == 4
    assert bitacora.racha_actual(regs[3:], hoy) == 0
    assert bitacora.mejor_racha(regs) == 4
    assert bitacora.mejor_racha([]) == 0


def test_resumen_del_mes_y_lo_que_ahorra_la_altura():
    regs = [
        {"fecha": "2026-12-01", "actividad": "Trote", "duracion_min": 30, "distancia_km": 5.0,
         "pm25_inhalado_ug": 60.0, "pureza_relativa_pct": 0},
        {"fecha": "2026-12-01", "actividad": "Trekking", "duracion_min": 90, "distancia_km": None,
         "pm25_inhalado_ug": 30.0, "pureza_relativa_pct": 25},
        {"fecha": "2026-11-30", "actividad": "Trote", "duracion_min": 10, "pm25_inhalado_ug": 1.0},
    ]
    mes = bitacora.del_mes(regs, 2026, 12)
    r = bitacora.resumen(mes)
    assert (r["n"], r["dias"], r["minutos"], r["km"], r["con_km"]) == (2, 1, 120, 5.0, 1)
    assert r["pm25"] == 90.0 and r["evitado"] == 10.0
    assert r["actividades"] == {"Trote": 1, "Trekking": 1}
    assert bitacora.datos_calendario(regs, 2026, 12) == {1: {"n": 2, "pm25": 90.0, "km": 5.0, "min": 120.0}}


def test_lugares_se_agrupan_por_nombre():
    regs = [
        {"fecha": "2026-12-01", "comuna_lugar": "Cerro Manquehue", "actividad": "Trekking", "lat": -33.35, "lon": -70.57,
         "pm25_inhalado_ug": 10.0, "altitud_m": 1350},
        {"fecha": "2026-12-05", "comuna_lugar": "cerro manquehue", "actividad": "Trote", "lat": -33.35, "lon": -70.57,
         "pm25_inhalado_ug": 5.0, "altitud_m": 900},
        {"fecha": "2026-12-03", "comuna_lugar": "Ñuñoa", "actividad": "Caminata"},
        {"fecha": "2026-12-04", "comuna_lugar": "Un lugar inventado", "actividad": "Caminata"},
    ]
    puntos, sin_ubicar = bitacora.lugares_registrados(regs)
    cerro = next(p for p in puntos if p["clave"] == bitacora.clave_lugar("Cerro Manquehue"))
    assert (cerro["visitas"], cerro["ultima"], cerro["pm25"], cerro["altitud"]) == (2, "2026-12-05", 15.0, 1350)
    assert cerro["actividades"] == "Trekking, Trote"
    assert any(p["lugar"] == "Ñuñoa" for p in puntos)
    assert sin_ubicar == ["Un lugar inventado"]

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import pytest

from src.datos import almacen
from src.dominio import aire_salidas, bitacora, interpretacion
from src.dominio.hora import hoy_local
from src.ui import bitacora as ui


@pytest.fixture(autouse=True)
def base(tmp_path, monkeypatch):
    ruta = tmp_path / "estado" / "bitacora.sqlite3"
    monkeypatch.setattr(almacen, "BITACORA_DB", ruta)
    return ruta


AIRE = {"pm25": 20.0, "condicion": "Bueno", "fuente": "prueba", "estimado": False}


def _salida(usuario="ana", fecha="2026-12-01", lugar="Ñuñoa", **kw):
    return bitacora.agregar_registro(
        usuario, fecha, lugar, "Trote", "", **{"duracion_min": 30, "aire": AIRE, **kw},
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


def test_una_salida_guarda_solo_lo_anotado_y_el_aire_de_ese_dia():
    bitacora.registrar_usuario("ana", "Ana", "clave1")
    _salida(altitud_m=1800)
    r = bitacora.listar_registros("ana")[0]
    assert (r["altitud_m"], r["pm25_aire"], r["condicion_aire"], r["aire_origen"]) == (1800, 20, "Bueno", "medido")
    assert r["pureza_relativa_pct"] is r["pm25_inhalado_ug"] is r["pm10_inhalado_ug"] is None
    _salida(fecha="2026-12-02")
    assert bitacora.listar_registros("ana")[0]["altitud_m"] is None


def test_una_salida_sin_aire_se_guarda():
    bitacora.registrar_usuario("ana", "Ana", "clave1")
    assert _salida(aire=None)[0]
    r = bitacora.listar_registros("ana")[0]
    assert r["duracion_min"] == 30 and bitacora.aire_del_dia(r) is None
    assert all(r[c] is None for c in ("pm25_aire", "condicion_aire", "fuente_aire", "aire_origen"))
    assert aire_salidas.resumen([r], 2026, 12)["sin_condicion"] == 1


def test_el_aire_de_otro_momento_no_cuenta_como_el_del_dia():
    """Antes de `aire_origen` se guardaba la última medición horaria, aunque la salida fuera de otro día."""
    antigua = {"fecha": "2026-12-14", "actividad": "Trote", "duracion_min": 30, "pm25_aire": 17.0, "condicion_aire": "Bueno",
               "fuente_aire": "Estación X · medición 09-12 05:00"}
    assert bitacora.aire_del_dia(antigua) is None
    r = aire_salidas.resumen([antigua], 2026, 12)
    assert (r["pm25"], r["condiciones"], r["sin_condicion"]) == (None, [], 1)


def test_las_salidas_sin_dato_no_cuentan_como_aire_sucio():
    buena = {"fecha": "2026-12-02", "duracion_min": 30, "pm25_aire": 10.0, "condicion_aire": "Bueno", "aire_origen": "medido"}
    sin = {"fecha": "2026-12-03", "duracion_min": 30}
    assert "1 de 1 con aire bueno" in str(ui.tu_aire(aire_salidas.resumen([buena, sin], 2026, 12), 2026, 12))
    assert "con aire bueno" not in str(ui.tu_aire(aire_salidas.resumen([sin], 2026, 12), 2026, 12))


@pytest.mark.parametrize("columna", ["pm25_aire REAL", "lugar_entero INTEGER", "aire_origen TEXT"])
def test_las_bases_anteriores_ganan_las_columnas_nuevas(base, columna):
    base.parent.mkdir(parents=True)
    with sqlite3.connect(base) as con:
        con.executescript(almacen.ESQUEMA.replace(f"    {columna},\n", ""))
        con.execute("INSERT INTO usuarios VALUES ('ana', 'Ana', 's', 'h', '2026-12-01', NULL)")
        con.execute("INSERT INTO salidas (id, usuario, fecha, actividad, comuna_lugar, creado) "
                    "VALUES ('x', 'ana', '2026-12-01', 'Trote', 'Ñuñoa', '2026-12-01')")
    assert bitacora.listar_registros("ana")[0][columna.split()[0]] is None


def test_tu_aire_promedia_lo_medido_segun_la_duracion():
    regs = [
        {"fecha": "2026-12-02", "actividad": "Trote", "duracion_min": 30, "pm25_aire": 10.0, "condicion_aire": "Bueno",
         "aire_origen": "medido"},
        {"fecha": "2026-12-05", "actividad": "Trekking", "duracion_min": 90, "pm25_aire": 40.0,
         "condicion_aire": "Regular", "aire_origen": "medido"},
        {"fecha": "2026-12-09", "actividad": "Trote", "duracion_min": 20, "pm25_aire": 99.0, "condicion_aire": "Bueno",
         "aire_origen": "estimado"},
        {"fecha": "2026-10-01", "actividad": "Caminata", "duracion_min": 60, "pm25_aire": 7.0, "condicion_aire": "Bueno",
         "aire_origen": "medido"},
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


def test_resumen_del_mes():
    regs = [
        {"fecha": "2026-12-01", "actividad": "Trote", "duracion_min": 30, "distancia_km": 5.0},
        {"fecha": "2026-12-01", "actividad": "Trekking", "duracion_min": 90, "distancia_km": None},
        {"fecha": "2026-11-30", "actividad": "Trote", "duracion_min": 10},
    ]
    mes = bitacora.del_mes(regs, 2026, 12)
    r = bitacora.resumen(mes)
    assert (r["n"], r["dias"], r["minutos"], r["km"], r["con_km"]) == (2, 1, 120, 5.0, 1)
    assert r["actividades"] == {"Trote": 1, "Trekking": 1}
    assert bitacora.datos_calendario(regs, 2026, 12) == {1: {"n": 2, "km": 5.0, "min": 120.0}}


def test_lugares_se_agrupan_por_nombre():
    regs = [
        {"fecha": "2026-12-01", "comuna_lugar": "Cerro Manquehue", "actividad": "Trekking", "lat": -33.35, "lon": -70.57,
         "altitud_m": 1350},
        {"fecha": "2026-12-05", "comuna_lugar": "cerro manquehue", "actividad": "Trote", "lat": -33.35, "lon": -70.57,
         "altitud_m": 900},
        {"fecha": "2026-12-03", "comuna_lugar": "Ñuñoa", "actividad": "Caminata"},
        {"fecha": "2026-12-04", "comuna_lugar": "Un lugar inventado", "actividad": "Caminata"},
    ]
    puntos, sin_ubicar = bitacora.lugares_registrados(regs)
    cerro = next(p for p in puntos if p["clave"] == bitacora.clave_lugar("Cerro Manquehue"))
    assert (cerro["visitas"], cerro["ultima"], cerro["altitud"]) == (2, "2026-12-05", 1350)
    assert cerro["actividades"] == "Trekking, Trote"
    assert any(p["lugar"] == "Ñuñoa" for p in puntos)
    assert sin_ubicar == ["Un lugar inventado"]

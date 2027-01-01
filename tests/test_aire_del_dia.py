"""El aire de una salida es el de su fecha: con qué mediciones se calcula y cuándo queda sin dato."""
import flask
import pandas as pd
import pytest

pytest.importorskip("dash")

import main  # noqa: E402,F401  registra las páginas
from pages import bitacora as pagina  # noqa: E402
from src.datos import observaciones, pronostico, simulacion  # noqa: E402
from src.dominio import aire_lugar, bitacora, comuna, lugares, rutas  # noqa: E402
from src.dominio.aire_lugar import aire_en  # noqa: E402
from src.dominio.hora import TZ_LOCAL, hoy_local  # noqa: E402
from src.ui import estado  # noqa: E402
from tests.conftest import RM, _filas  # noqa: E402

HOY = hoy_local()
AYER, ANTEAYER = HOY - pd.Timedelta(days=1), HOY - pd.Timedelta(days=2)
LUGAR = (-33.40, -70.60)  # a unos 8 km de las dos estaciones de prueba de la Región Metropolitana
TEMUCO = (-38.74, -72.59)


@pytest.fixture(autouse=True)
def sin_red(monkeypatch):
    monkeypatch.setattr(lugares, "_consultar_osm", lambda _: None)


def _dia(dia, pm25, horas=24, key=20, nombre="Del día", lugar=LUGAR, pm10=None, horas_pm10=None):
    """Mediciones de las primeras `horas` de un día; el MP10 puede tener menos."""
    f = _filas(key, nombre, "Providencia", RM, *lugar, pm25, pd.Timestamp(dia) + pd.Timedelta(hours=horas - 1)).tail(horas)
    f["pm10"] = [(pm10 if pm10 is not None else pm25) if i < (horas if horas_pm10 is None else horas_pm10) else None
                 for i in range(horas)]
    observaciones.guardar(f)


def test_cada_fecha_usa_las_mediciones_de_ese_dia(con_datos):
    _dia(AYER, 40.0)
    _dia(ANTEAYER, 60.0)
    assert (aire_en(LUGAR, dia=AYER)["pm25"], aire_en(LUGAR, dia=AYER)["condicion"]) == (40.0, "Bueno")
    a = aire_en(LUGAR, dia=ANTEAYER)
    assert (a["pm25"], a["condicion"], a["estimado"]) == (60.0, "Regular", False)
    assert f"promedio del {ANTEAYER:%d-%m}" in a["fuente"] and "Estación Del día" in a["fuente"]


def test_el_aire_de_un_dia_es_la_media_movil_de_su_ultima_hora(con_datos):
    f = _filas(20, "Del día", "Providencia", RM, *LUGAR, 10.0, pd.Timestamp(HOY) + pd.Timedelta(hours=2)).tail(30)
    f.loc[f["hora"] == pd.Timestamp(AYER) + pd.Timedelta(hours=23), "pm25"] = 34.0  # la que cubre de 0 a 24 h de ayer
    f.loc[f["hora"] >= pd.Timestamp(HOY), "pm25"] = 500.0
    observaciones.guardar(f)
    assert aire_en(LUGAR, dia=AYER)["pm25"] == 34.0


@pytest.mark.parametrize(("horas", "estacion"), [(18, "Del día"), (17, "Lejana")])
def test_si_no_cubre_18_horas_del_dia_pasa_a_la_siguiente_estacion(con_datos, horas, estacion):
    viejo = HOY - pd.Timedelta(days=5)
    _dia(viejo, 20.0, horas)
    _dia(viejo, 30.0, 24, key=21, nombre="Lejana", lugar=(-33.50, -70.60))
    _dia(viejo, 99.0, 24, key=22, nombre="A más de 25 km", lugar=(-33.10, -70.60))
    assert f"Estación {estacion}" in aire_en(LUGAR, dia=viejo)["fuente"]


def test_sin_mediciones_suficientes_ese_dia_no_hay_dato(con_datos):
    viejo = HOY - pd.Timedelta(days=5)
    assert aire_en(LUGAR)["pm25"] and aire_en(LUGAR, dia=viejo) is None
    _dia(viejo, 20.0, 17)
    assert aire_en(LUGAR, dia=viejo) is None
    assert aire_en(LUGAR, dia=HOY + pd.Timedelta(days=1)) is None


def test_el_mp10_cuenta_solo_si_tambien_cubre_18_horas(con_datos):
    _dia(AYER, 20.0, pm10=200.0, horas_pm10=18)
    assert aire_en(LUGAR, dia=AYER)["condicion"] == "Alerta"
    _dia(AYER, 20.0, pm10=200.0, horas_pm10=17)
    assert aire_en(LUGAR, dia=AYER)["condicion"] == "Bueno"


def test_sin_estacion_ese_dia_usa_el_modelo_de_ese_dia(con_datos, con_pronostico):
    a = aire_en((-18.48, -70.30), dia=AYER)
    assert a["estimado"] and a["pm25"] == pytest.approx(8.0) and f"CAMS, promedio del {AYER:%d-%m}" in a["fuente"]
    assert aire_en((-18.48, -70.30), dia=ANTEAYER) is None  # el modelo de prueba empieza ayer
    assert aire_en((-18.48, -70.30), dia=HOY + pd.Timedelta(days=1)) is None  # un pronóstico no es el aire de una salida


def test_una_comuna_extensa_usa_su_estacion_tambien_en_el_pasado(con_datos):
    c = comuna.buscar("Antofagasta")
    f = _filas(30, "Antofagasta", "Antofagasta", "Región de Antofagasta", -23.65, -70.40, 15.0, pd.Timestamp(HOY))
    observaciones.guardar(f)
    assert "km del centro de la comuna" in aire_en((c.lat, c.lon), c.nombre, AYER)["fuente"]
    assert aire_en((c.lat, c.lon), dia=AYER) is None


def test_hoy_es_el_mismo_promedio_de_inicio(con_datos):
    f = _filas(1, "Parque O'Higgins", "Santiago", RM, -33.46, -70.66, 30.0, comuna.estado("Santiago").dia.medido.replace(tzinfo=None))
    f.loc[f.index[-1], "pm25"] = 55.0
    observaciones.guardar(f)
    d, c = comuna.estado("Santiago").dia, comuna.buscar("Santiago")
    for dia in (None, HOY):
        a = aire_en((c.lat, c.lon), dia=dia)
        assert (a["pm25"], a["condicion"]) == (d.pm25, d.clas.condicion) == (55.0, "Regular")
    assert "promedio de 24 h hasta el" in a["fuente"]


@pytest.mark.parametrize(("ahora", "medida", "vale"), [
    ("2026-12-20 15:00", "2026-12-20 01:00", True), ("2026-12-20 15:00", "2026-12-19 23:00", False),
    ("2026-12-20 03:00", "2026-12-19 21:00", True), ("2026-12-20 03:00", "2026-12-19 20:00", False)])
def test_hoy_no_usa_una_medicion_vieja(monkeypatch, ahora, medida, vale):
    ahora = pd.Timestamp(ahora, tz=TZ_LOCAL)
    monkeypatch.setattr(aire_lugar, "ahora_local", lambda: ahora + pd.Timedelta(minutes=25))
    filas = pd.DataFrame({"timestamp": [pd.Timestamp(medida, tz=TZ_LOCAL)]})
    assert len(aire_lugar._vigentes(filas, ahora.date())) == int(vale)


def test_si_las_descargas_estan_detenidas_hoy_queda_sin_medicion(tmp_path, monkeypatch, sin_datos, con_pronostico):
    monkeypatch.setattr(observaciones, "OBS_DB", tmp_path / "vieja.sqlite3")
    _dia(HOY - pd.Timedelta(days=5), 30.0)
    assert comuna.estado("Providencia").dia.pm25 == 30.0  # Inicio la muestra con su fecha
    assert aire_en(LUGAR) is None and aire_en((-33.45, -70.65))["estimado"]


def _guardar(sel, fecha):
    with main.server.test_request_context():
        flask.session["usuario"] = "ana"
        salida = pagina._guardar(1, {"usuario": "ana"}, fecha, lugares.codificar(sel), "Trote", 30, None, None, "", 0, None)
    return salida, bitacora.listar_registros("ana")


def test_el_formulario_guarda_el_aire_de_la_fecha_elegida(con_datos):
    bitacora.registrar_usuario("ana", "Ana", "secreto")
    _dia(ANTEAYER, 60.0)
    sel = {"nombre": "Mi plaza", "lat": LUGAR[0], "lon": LUGAR[1]}
    previa = str(pagina._estimar("Trote", lugares.codificar(sel), 30, None, ANTEAYER.isoformat()))
    salida, regs = _guardar(sel, ANTEAYER.isoformat())
    assert "60" in previa and "Aire cargado" in previa and "60 µg/m³ de MP2,5" in salida[3]
    assert (regs[0]["fecha"], regs[0]["pm25_aire"], regs[0]["condicion_aire"]) == (ANTEAYER.isoformat(), 60.0, "Regular")


@pytest.mark.parametrize(("sel", "fecha"), [
    ({"nombre": "Mi cerro secreto"}, HOY.isoformat()),
    ({"nombre": "Mi plaza", "lat": LUGAR[0], "lon": LUGAR[1]}, "2020-01-01")])
def test_una_salida_sin_dato_de_aire_se_guarda_con_aviso(con_datos, sel, fecha):
    bitacora.registrar_usuario("ana", "Ana", "secreto")
    previa = str(pagina._estimar("Trote", lugares.codificar(sel), 30, None, fecha))
    salida, regs = _guardar(sel, fecha)
    assert "se guarda" in previa and salida[0] == "" and "sin dato de aire" in salida[3]
    assert (regs[0]["comuna_lugar"], regs[0]["pm25_aire"], regs[0]["aire_origen"]) == (sel["nombre"], None, None)


@pytest.mark.parametrize(("fecha", "mensaje"), [
    (None, "Fecha inválida"), ("no es fecha", "Fecha inválida"), ((HOY + pd.Timedelta(days=1)).isoformat(), "futura")])
def test_una_fecha_invalida_no_se_guarda(con_datos, fecha, mensaje):
    bitacora.registrar_usuario("ana", "Ana", "secreto")
    salida, regs = _guardar({"nombre": "Santiago"}, fecha)
    assert mensaje in str(salida[0]) and regs == []


def test_las_rutas_se_ordenan_por_el_aire_y_no_por_la_altura(con_datos, monkeypatch):
    base = {"circuito": True, "sube_m": 100, "baja_m": 100, "cota_min": 600, "operador": None, "comuna": None, "lineas": []}
    sucia, limpia = (-33.46, -70.66), (-33.38, -70.52)
    monkeypatch.setattr(rutas, "catalogo", lambda: tuple(
        {**base, "id": n, "nombre": n, "inicio": inicio, "cota_max": cota, "largo_km": km} for n, inicio, cota, km in
        (("alta y sucia", sucia, 4000, 2), ("limpia larga", limpia, 700, 12), ("limpia corta", limpia, 700, 3),
         ("sin aire", TEMUCO, 900, 1))))
    assert [s["id"] for s in rutas.sugeridas()] == ["limpia corta", "limpia larga", "alta y sucia", "sin aire"]


def test_una_simulacion_no_se_guarda(con_datos, monkeypatch):
    bitacora.registrar_usuario("ana", "Ana", "secreto")
    monkeypatch.setattr(simulacion, "escenario", lambda: "alerta")
    ok, msg = bitacora.agregar_registro("ana", HOY.isoformat(), "Santiago", "Trote")
    assert not ok and "simulación" in msg


@pytest.mark.parametrize(("horas25", "horas10", "esperado"), [
    (24, 1, "Bueno"), (24, 17, "Bueno"), (24, 18, "Emergencia"), (18, 24, "Emergencia"), (17, 24, None)])
@pytest.mark.parametrize("pasado", [True, False])
def test_el_modelo_exige_18_horas_a_cada_contaminante(con_datos, con_pronostico, pasado, horas25, horas10, esperado):
    fin = pd.Timestamp(AYER) + pd.Timedelta(hours=23) if pasado else comuna.clima_comunal.hora_actual()
    horas = pd.date_range(end=fin, periods=24, freq="h")
    pronostico.guardar_aire(pd.DataFrame({
        "comuna": "Arica", "hora": horas, "pm25": [10.0 if i < horas25 else None for i in range(24)],
        "pm10": [350.0 if i < horas10 else None for i in range(24)], "o3": 30.0, "no2": 5.0}))
    a = pagina._aire_para({"nombre": "Arica"}, AYER if pasado else None)
    assert (a and a["condicion"]) == esperado
    if not pasado:
        fila = comuna.aire_comunas("Región de Arica y Parinacota").set_index("comuna").loc["Arica"]
        inicio = comuna.estado("Arica").estimado
        assert (None if pd.isna(fila["est_cond"]) else fila["est_cond"]) == (inicio and inicio["cond"]) == esperado
        texto = str(estado.mosaico(comuna.estado("Arica")))
        assert "nan" not in texto and ("MP10 sin dato" in texto) == (esperado == "Bueno")


def test_el_calendario_avanza_sin_reiniciar_el_servidor(monkeypatch):
    nuevo = HOY + pd.Timedelta(days=3)
    monkeypatch.setattr(pagina, "hoy_local", lambda: nuevo)
    for disparo, llamada in (("bit-nueva", lambda: pagina._abrir(1, None, [], True)),
                             ("bit-hoy", lambda: pagina._fecha_rapida(1, None))):
        monkeypatch.setattr(pagina, "ctx", type("C", (), {"triggered_id": disparo}))
        salida = llamada()
        assert salida[-1] == nuevo.isoformat()
        assert nuevo.isoformat() in salida[:-1]

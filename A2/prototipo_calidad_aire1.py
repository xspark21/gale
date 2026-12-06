#!/usr/bin/env python3
"""Calidad del aire prevista, meteorología y medidas (Región Metropolitana) · versión para usuarios finales.

Qué muestra para el día elegido:
  1. Condición de calidad del aire prevista: Bueno, Regular, Alerta, Preemergencia o Emergencia.
  2. Qué conviene hacer y qué evitar, según el perfil (General, Grupos sensibles, Deporte al aire libre).
  3. Meteorología traducida a su efecto práctico sobre la ventilación.
  Los detalles técnicos (concentraciones, medidas de la autoridad, umbrales, notas) quedan en secciones colapsables.

Datos: la vista lee SIEMPRE el estado externo (`obtener_estado`), nunca controles de prueba.
  - GET  /api/estado  -> estado vigente en JSON (lo mismo que consume la vista).
  - POST /api/estado  -> actualiza el estado; exige `Authorization: Bearer <TOKEN_ACTUALIZACION>`.
  GET  /api/escenarios            -> lista los casos de prueba del catálogo (escenarios.json).
  POST /api/escenarios/<nombre>   -> activa uno (mismo token). Opcionales: ?inicio=AAAA-MM-DD  ?real=1
  Formato (ver estado_ejemplo.json): {"fuente", "actualizado", "demo", "dias": [{"fecha", "pm10", "pm25",
  "cielo", "tmin", "tmax", "viento", "dir", "hum", "lluvia", "vent", "inversion"}, ...]}

Variables de entorno:
  FUENTE_DATOS          URL (http/https) o ruta de un JSON con el estado. Si no se define, se lee ESTADO_PATH.
  ESCENARIOS_PATH       catálogo de casos de prueba (escenarios.json junto al script; si no existe, usa los integrados).
  ESTADO_PATH           archivo donde POST /api/estado guarda el estado (por defecto estado.json).
  TOKEN_ACTUALIZACION   clave para POST /api/estado (si está vacía, la actualización externa queda deshabilitada).
  MAX_ANTIGUEDAD_HORAS  desde cuántas horas se avisa que el dato está desactualizado (12).
  REFRESCO_SEGUNDOS     cada cuánto la vista vuelve a leer el estado (300).
  DEMO_ESCENARIO        escenario de demostración si no hay ninguna fuente (alerta).
  HOST, PORT            para `python prototipo_calidad_aire.py` (127.0.0.1, 8050).

Sin fuente ni archivo, la app muestra DATOS DE DEMOSTRACIÓN, claramente rotulados: no son un pronóstico oficial.

Local:        pip install -r requirements.txt   y   python prototipo_calidad_aire.py   ->  http://127.0.0.1:8050
Producción:   gunicorn prototipo_calidad_aire:server --bind 0.0.0.0:$PORT --workers 2

La clasificación usa la tabla entregada (concentración media de 24 h, en µg/m³):
    Condición       MP10   MP2,5   ICAP
    Regular         130     50      100
    Alerta          180     80      200
    Preemergencia   230    110      300
    Emergencia      330    170      500
Regla: cada contaminante alcanza la condición cuyo umbral iguala o supera (>=); la condición final es la
más desfavorable de los dos (así lo establece el Plan Operacional GEC: "el episodio más desfavorable").
"""
from __future__ import annotations

import hmac
import json
import logging
import math
import os
import tempfile
import urllib.request
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone

try:
    from dash import ALL, Dash, Input, Output, ctx, dcc, html
    from dash.exceptions import PreventUpdate
except ImportError:  # permite usar y probar la lógica sin Dash instalado
    ALL = Dash = Input = Output = ctx = dcc = html = None

    class PreventUpdate(Exception):
        pass

# =====================================================================================
# 1. CLASIFICACIÓN (lógica pura, sin interfaz)
# =====================================================================================
CONDICIONES = ("Bueno", "Regular", "Alerta", "Preemergencia", "Emergencia")


@dataclass(frozen=True)
class Umbral:
    condicion: str
    pm10: float   # µg/m³, promedio 24 h
    pm25: float   # µg/m³, promedio 24 h
    icap: int


# De mayor a menor gravedad. "Bueno" es todo lo que queda bajo el umbral de Regular.
UMBRALES = (
    Umbral("Emergencia", 330, 170, 500),
    Umbral("Preemergencia", 230, 110, 300),
    Umbral("Alerta", 180, 80, 200),
    Umbral("Regular", 130, 50, 100),
)


@dataclass(frozen=True)
class Clasificacion:
    condicion: str
    cond_pm10: str
    cond_pm25: str
    determinante: str  # "PM10", "PM2,5" o "PM10 y PM2,5"


def _validar_conc(valor, nombre: str) -> float:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor):
        raise ValueError(f"{nombre}: ingresa un número.")
    if not 0 <= valor <= 2000:
        raise ValueError(f"{nombre} debe estar entre 0 y 2000 µg/m³ (recibido {valor:g}).")
    return float(valor)


def categoria_de(valor: float, contaminante: str) -> str:
    """Condición alcanzada por un contaminante ('pm10' o 'pm25')."""
    if contaminante not in ("pm10", "pm25"):
        raise ValueError("contaminante debe ser 'pm10' o 'pm25'")
    v = _validar_conc(valor, "Concentración")
    for u in UMBRALES:
        if v >= getattr(u, contaminante):
            return u.condicion
    return "Bueno"


def clasificar(pm10: float, pm25: float) -> Clasificacion:
    pm10, pm25 = _validar_conc(pm10, "PM10"), _validar_conc(pm25, "PM2,5")
    if pm10 < pm25:
        raise ValueError("PM10 no puede ser menor que PM2,5 (PM10 = PM2,5 + fracción gruesa).")
    c10, c25 = categoria_de(pm10, "pm10"), categoria_de(pm25, "pm25")
    r10, r25 = CONDICIONES.index(c10), CONDICIONES.index(c25)
    final = CONDICIONES[max(r10, r25)]
    det = "PM10 y PM2,5" if r10 == r25 else ("PM10" if r10 > r25 else "PM2,5")
    return Clasificacion(final, c10, c25, det)


def en_periodo_gec(d: date) -> bool:
    """Gestión de Episodios Críticos (RM): del 1 de mayo al 31 de agosto, ambos inclusive."""
    return 5 <= d.month <= 8


ESTILO = {  # color de fondo, color de texto, emoji, significado breve
    "Bueno": ("#2e9e5b", "#ffffff", "🟢", "Concentraciones bajo los niveles de la norma de 24 horas. Puedes hacer tus actividades habituales."),
    "Regular": ("#f2c230", "#222222", "🟡", "Concentraciones sobre el nivel de la norma de 24 horas, sin episodio crítico declarado. Algunas personas sensibles pueden notar molestias."),
    "Alerta": ("#f28c28", "#222222", "🟠", "Episodio crítico (nivel 1). La contaminación puede afectar la salud, sobre todo de los grupos sensibles."),
    "Preemergencia": ("#d64545", "#ffffff", "🔴", "Episodio crítico (nivel 2). Contaminación alta: se aplican medidas más estrictas y se recomienda reducir la exposición."),
    "Emergencia": ("#7b1f4b", "#ffffff", "🟣", "Episodio crítico (nivel 3, el más alto). Contaminación muy alta: máxima precaución y restricción de actividades."),
}

# =====================================================================================
# 2. METEOROLOGÍA
# =====================================================================================
CIELOS = {"Despejado": "☀️", "Parcialmente nublado": "⛅", "Nublado": "☁️", "Lluvia": "🌧️"}
DIRECCIONES = ("N", "NE", "E", "SE", "S", "SO", "O", "NO")
VENTILACION = ("Buena", "Regular", "Mala")


@dataclass(frozen=True)
class Meteo:
    cielo: str
    t_min: float
    t_max: float
    viento_ms: float
    viento_dir: str
    humedad: float        # %
    prob_lluvia: float    # %
    inversion: bool       # inversión térmica
    ventilacion: str      # Buena / Regular / Mala (dato del pronóstico, no se calcula aquí)


@dataclass(frozen=True)
class Pronostico:
    pm10: float
    pm25: float
    meteo: Meteo


def describir_meteo(m: Meteo) -> str:
    partes = [f"{m.cielo}, mínima {m.t_min:.0f} °C y máxima {m.t_max:.0f} °C.",
              f"Viento del {m.viento_dir} a {m.viento_ms:.1f} m/s ({m.viento_ms * 3.6:.0f} km/h), humedad {m.humedad:.0f} %."]
    if m.prob_lluvia >= 50:
        partes.append(f"Probabilidad de precipitación de {m.prob_lluvia:.0f} %: la lluvia ayuda a limpiar el aire.")
    elif m.prob_lluvia > 0:
        partes.append(f"Probabilidad de precipitación de {m.prob_lluvia:.0f} %.")
    if m.inversion:
        partes.append("Hay inversión térmica: el aire frío queda atrapado bajo una capa más cálida y los contaminantes se acumulan cerca del suelo.")
    partes.append({"Buena": "Buena ventilación: la atmósfera dispersa los contaminantes.",
                   "Regular": "Ventilación regular: la dispersión es parcial.",
                   "Mala": "Mala ventilación: hay poca dispersión y los contaminantes tienden a acumularse."}[m.ventilacion])
    return " ".join(partes)


def validar_meteo(m: Meteo) -> None:
    if m.cielo not in CIELOS:
        raise ValueError("Cielo no reconocido.")
    if m.viento_dir not in DIRECCIONES:
        raise ValueError("Dirección del viento no reconocida.")
    if m.ventilacion not in VENTILACION:
        raise ValueError("Ventilación no reconocida.")
    for nombre, v, lo, hi in (("Temperatura mínima", m.t_min, -30, 50), ("Temperatura máxima", m.t_max, -30, 50),
                              ("Viento", m.viento_ms, 0, 40), ("Humedad", m.humedad, 0, 100),
                              ("Probabilidad de lluvia", m.prob_lluvia, 0, 100)):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise ValueError(f"{nombre}: ingresa un número.")
        if not lo <= v <= hi:
            raise ValueError(f"{nombre} debe estar entre {lo} y {hi} (recibido {v:g}).")
    if m.t_min > m.t_max:
        raise ValueError("La temperatura mínima no puede superar a la máxima.")


def pronostico_manual(d: dict) -> Pronostico:
    """Construye un pronóstico desde el panel de ingreso manual (valida todo)."""
    pm10, pm25 = _validar_conc(d.get("pm10"), "PM10"), _validar_conc(d.get("pm25"), "PM2,5")
    meteo = Meteo(cielo=d.get("cielo"), t_min=d.get("tmin"), t_max=d.get("tmax"), viento_ms=d.get("viento"),
                  viento_dir=d.get("dir"), humedad=d.get("hum"), prob_lluvia=d.get("lluvia"),
                  inversion=bool(d.get("inversion")), ventilacion=d.get("vent"))
    validar_meteo(meteo)
    clasificar(pm10, pm25)  # valida la consistencia PM10 >= PM2,5
    return Pronostico(pm10, pm25, meteo)


# =====================================================================================
# 3. MEDIDAS POR CONDICIÓN
#    Basadas en: Plan Operacional de Gestión de Episodios Críticos (GEC) 2026, SEREMI del Medio
#    Ambiente RM; declaraciones de episodios 2026 (Delegación Presidencial RM); recomendaciones del
#    Ministerio de Salud y del Ministerio de Educación. Es un RESUMEN informativo, no texto legal:
#    el detalle (dígitos, horarios, industrias) lo fija la resolución de cada episodio.
# =====================================================================================
GRUPOS_SENSIBLES = "niños y niñas, adultos mayores, embarazadas y personas con asma, EPOC o enfermedades cardiovasculares"
_N95 = "una mascarilla N95 (o equivalente certificada) bien ajustada; las de tela o quirúrgicas filtran poco las partículas finas"

MEDIDAS = {
    "Bueno": {
        "autoridad": [
            "No se declara episodio crítico: no hay medidas extraordinarias.",
            "Siguen vigentes las medidas permanentes del período GEC (1 de mayo al 31 de agosto), como la restricción vehicular permanente.",
        ],
        "personas": {
            "Todas las personas": ["Puedes hacer tus actividades habituales, incluida la actividad física al aire libre.",
                                   "Es un buen momento para ventilar tu vivienda."],
            "Grupos sensibles": ["Mantén tu tratamiento al día si tienes una enfermedad respiratoria o cardiovascular."],
            "Mascarilla": ["No se necesita mascarilla por la calidad del aire."],
        },
    },
    "Regular": {
        "autoridad": [
            "No hay episodio crítico declarado: no se activan medidas extraordinarias.",
            "Se mantienen las medidas permanentes del período GEC (1 de mayo al 31 de agosto) y el monitoreo en tiempo real en SINCA.",
        ],
        "personas": {
            "Todas las personas": ["Puedes hacer tus actividades habituales; evita el ejercicio intenso en zonas de mucho tráfico.",
                                   "Revisa el pronóstico antes de planificar actividades largas al aire libre."],
            "Grupos sensibles": [f"Si perteneces a un grupo sensible ({GRUPOS_SENSIBLES}), reduce los esfuerzos prolongados al aire libre y atiende síntomas como tos o falta de aire."],
            "Mascarilla": [f"No es necesaria para la mayoría. Si quieres reducir tu exposición en zonas de mucho tráfico, usa {_N95}."],
        },
    },
    "Alerta": {
        "autoridad": [
            "Prohibición de calefactores residenciales a leña y otros derivados de la madera en toda la Región Metropolitana (se exceptúan los de pellet).",
            "Restricción vehicular: se aplica la restricción permanente, según el calendario vigente.",
            "Prohibición de quemas agrícolas, fiscalizada por SAG y CONAF.",
            "Educación Física: el Mineduc recomienda no suspender las clases, pero bajar la intensidad, idealmente bajo techo.",
            "Fiscalización intensificada de las medidas (SEREMI de Salud, Carabineros, municipios y SMA).",
        ],
        "personas": {
            "Todas las personas": ["Evita la actividad física intensa al aire libre; si entrenas, hazlo bajo techo o con menos intensidad.",
                                   "No uses calefactores a leña (está prohibido, salvo pellet) ni hagas quemas.",
                                   "Cierra puertas y ventanas en las horas de mayor contaminación.",
                                   "Si puedes, prefiere el transporte público y evita usar el auto."],
            "Grupos sensibles": [f"{GRUPOS_SENSIBLES.capitalize()}: reduce el tiempo al aire libre y evita los esfuerzos.",
                                 "Si tienes dificultad para respirar o mareos, consulta a un servicio de salud (Salud Responde: 600 360 7777)."],
            "Mascarilla": [f"Si debes salir y quieres reducir tu exposición, usa {_N95}."],
        },
    },
    "Preemergencia": {
        "autoridad": [
            "Prohibición de calefactores residenciales a leña, pellet de madera y otros derivados de la madera en toda la Región Metropolitana.",
            "Paralización de las grandes fuentes estacionarias (industrias) que no cumplen sus metas anuales de reducción de emisiones.",
            "Restricción vehicular ampliada: más dígitos de placa restringidos para autos sin sello verde.",
            "Prohibición de quemas agrícolas.",
            "Educación Física: se sugiere modificar y/o suspender las clases y las actividades al aire libre.",
            "Fiscalización intensificada de las medidas.",
        ],
        "personas": {
            "Todas las personas": ["Evita la actividad física al aire libre; si necesitas moverte, que sea de baja intensidad y bajo techo.",
                                   "Cierra puertas y ventanas en las horas de mayor contaminación; si tienes purificador con filtro HEPA, úsalo.",
                                   "No uses leña ni pellet: calefacciona con electricidad u otra fuente que no queme madera.",
                                   "Respeta la restricción vehicular o, mejor, usa transporte público."],
            "Grupos sensibles": [f"{GRUPOS_SENSIBLES.capitalize()}: permanece en el interior todo lo posible y evita esfuerzos.",
                                 "Si tienes dificultad para respirar o mareos, consulta de inmediato (Salud Responde: 600 360 7777)."],
            "Mascarilla": [f"Si debes salir, usa {_N95}. Es un complemento: no reemplaza reducir la exposición."],
        },
    },
    "Emergencia": {
        "autoridad": [
            "Prohibición de calefactores residenciales a leña, pellet de madera y otros derivados de la madera en toda la Región Metropolitana.",
            "Paralización de las grandes fuentes estacionarias (industrias) según la resolución del episodio.",
            "Restricción vehicular ampliada respecto de Preemergencia, según la resolución del día.",
            "Prohibición de quemas agrícolas.",
            "Clases de Educación Física y actividades deportivas: se aplican las medidas que fije la resolución del día.",
            "Fiscalización intensificada de las medidas.",
        ],
        "personas": {
            "Todas las personas": ["Permanece en el interior y evita todo esfuerzo físico que no sea necesario.",
                                   "Mantén puertas y ventanas cerradas; si tienes purificador con filtro HEPA, úsalo.",
                                   "No uses leña ni pellet. Usa transporte público o evita desplazarte si no es indispensable."],
            "Grupos sensibles": [f"{GRUPOS_SENSIBLES.capitalize()}: evita salir y mantente en un ambiente cerrado y limpio.",
                                 "Si tienes dificultad para respirar o mareos, consulta de inmediato (Salud Responde: 600 360 7777)."],
            "Mascarilla": [f"Sal solo si es necesario y, en ese caso, usa {_N95}."],
        },
    },
}

NOTA_FUENTES = ("Resumen informativo basado en el Plan Operacional de Gestión de Episodios Críticos 2026 (SEREMI del Medio Ambiente RM), "
                "las declaraciones de episodios de 2026 y recomendaciones del Minsal y el Mineduc. No es texto legal: el detalle de cada "
                "medida (dígitos, horarios, industrias) lo fija la resolución de la Delegación Presidencial de cada episodio. "
                "Información oficial: sinca.mma.gob.cl y airerm.mma.gob.cl.")

# =====================================================================================
# 4. PRONÓSTICOS DE DEMOSTRACIÓN
# =====================================================================================
def _m(cielo, tmin, tmax, v, d, h, ll, inv, vent):
    return Meteo(cielo, tmin, tmax, v, d, h, ll, inv, vent)


@dataclass(frozen=True)
class Escenario:
    nombre: str
    descripcion: str
    dias: tuple  # tuple[Pronostico, ...]


ESCENARIOS = {
    "verano": Escenario("Verano despejado", "Días cálidos con buena ventilación.", (
        Pronostico(48, 15, _m("Despejado", 16, 31, 4.5, "SO", 35, 0, False, "Buena")),
        Pronostico(52, 17, _m("Despejado", 16, 32, 4.0, "SO", 32, 0, False, "Buena")),
        Pronostico(44, 13, _m("Parcialmente nublado", 15, 29, 5.0, "S", 40, 5, False, "Buena")))),
    "otono": Escenario("Otoño con ventilación regular", "La concentración sube y pasa a nivel Regular.", (
        Pronostico(105, 38, _m("Despejado", 8, 22, 2.5, "SO", 50, 0, False, "Regular")),
        Pronostico(135, 52, _m("Despejado", 7, 21, 1.8, "O", 55, 0, True, "Regular")),
        Pronostico(128, 55, _m("Parcialmente nublado", 8, 20, 2.0, "SO", 58, 10, True, "Regular")))),
    "alerta": Escenario("Invierno: episodio de Alerta", "Un episodio que se instala y se mantiene dos días.", (
        Pronostico(150, 70, _m("Despejado", 4, 15, 1.5, "NE", 65, 0, True, "Regular")),
        Pronostico(190, 88, _m("Despejado", 3, 14, 1.0, "NE", 70, 0, True, "Mala")),
        Pronostico(160, 95, _m("Nublado", 5, 13, 1.2, "O", 78, 20, True, "Mala")))),
    "preemergencia": Escenario("Invierno: episodio de Preemergencia", "Mala ventilación sostenida; el PM2,5 determina el nivel.", (
        Pronostico(200, 85, _m("Despejado", 2, 14, 1.0, "NE", 68, 0, True, "Mala")),
        Pronostico(260, 125, _m("Despejado", 1, 13, 0.8, "N", 72, 0, True, "Mala")),
        Pronostico(170, 112, _m("Nublado", 4, 12, 1.4, "O", 80, 30, True, "Mala")))),
    "emergencia": Escenario("Invierno: episodio de Emergencia", "Caso extremo con inversión térmica muy marcada.", (
        Pronostico(250, 120, _m("Despejado", 0, 13, 0.7, "N", 74, 0, True, "Mala")),
        Pronostico(345, 185, _m("Despejado", -1, 12, 0.5, "N", 76, 0, True, "Mala")),
        Pronostico(235, 108, _m("Parcialmente nublado", 2, 12, 1.0, "NO", 79, 10, True, "Mala")))),
}
MANUAL = "manual"
NOMBRES_DIA = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")


def etiqueta_dia(base: date, i: int, hoy: date) -> str:
    d = base + timedelta(days=i)
    if d == hoy:
        nombre = "Hoy"
    elif d == hoy + timedelta(days=1):
        nombre = "Mañana"
    else:
        nombre = NOMBRES_DIA[d.weekday()].capitalize()
    return f"{nombre} {d.day:02d}/{d.month:02d}"


# =====================================================================================
# 4b. CAPA DE DATOS EXTERNA (la vista solo habla con `obtener_estado`)
# =====================================================================================
log = logging.getLogger("calidad_aire")
FUENTE_DATOS = os.environ.get("FUENTE_DATOS", "").strip()
ESTADO_PATH = os.environ.get("ESTADO_PATH", "estado.json")
TOKEN_ACTUALIZACION = os.environ.get("TOKEN_ACTUALIZACION", "")
MAX_ANTIGUEDAD_H = float(os.environ.get("MAX_ANTIGUEDAD_HORAS", "12"))
REFRESCO_S = max(30, int(os.environ.get("REFRESCO_SEGUNDOS", "300")))
DEMO_ESCENARIO = os.environ.get("DEMO_ESCENARIO", "alerta")
try:
    from zoneinfo import ZoneInfo
    TZ_LOCAL, TZ_ETQ = ZoneInfo("America/Santiago"), ""
except Exception:  # sin base de zonas horarias (p. ej. Windows sin tzdata)
    TZ_LOCAL, TZ_ETQ = timezone.utc, " UTC"


class EstadoNoDisponible(Exception):
    """No hay datos vigentes ni un último estado válido para mostrar."""


@dataclass(frozen=True)
class Estado:
    dias: tuple                      # ((fecha, etiqueta, Pronostico), ...)
    demo: bool
    fuente: str
    actualizado: datetime | None
    aviso: str | None = None


def parse_estado(data, hoy: date | None = None) -> Estado:
    """Valida un estado externo (JSON ya cargado) con las mismas reglas de siempre: pronostico_manual + clasificar."""
    hoy = hoy or date.today()
    if not isinstance(data, dict) or not isinstance(data.get("dias"), list) or not 1 <= len(data["dias"]) <= 7:
        raise ValueError("El estado debe incluir entre 1 y 7 días.")
    dias = []
    for i, d in enumerate(data["dias"]):
        try:
            if not isinstance(d, dict):
                raise ValueError("formato inválido.")
            if not isinstance(d.get("inversion", False), bool):
                raise ValueError("inversion debe ser true o false.")
            fecha = date.fromisoformat(str(d["fecha"])[:10]) if d.get("fecha") else hoy + timedelta(days=i)
            pron = pronostico_manual(d)
        except (ValueError, TypeError) as e:
            raise ValueError(f"Día {i + 1}: {e}") from e
        dias.append((fecha, etiqueta_dia(fecha, 0, hoy), pron))
    act = data.get("actualizado")
    if act:
        act = datetime.fromisoformat(str(act).replace("Z", "+00:00"))
        if act.tzinfo is None:
            act = act.replace(tzinfo=timezone.utc)
    return Estado(tuple(dias), bool(data.get("demo")), str(data.get("fuente") or ""), act or None, data.get("aviso"))


def _dia_a_json(fecha: date | None, p: Pronostico) -> dict:
    d = {"fecha": fecha.isoformat()} if fecha else {}
    return {**d, "pm10": p.pm10, "pm25": p.pm25, "cielo": p.meteo.cielo, "tmin": p.meteo.t_min, "tmax": p.meteo.t_max,
            "viento": p.meteo.viento_ms, "dir": p.meteo.viento_dir, "hum": p.meteo.humedad, "lluvia": p.meteo.prob_lluvia,
            "vent": p.meteo.ventilacion, "inversion": p.meteo.inversion}


def estado_a_json(est: Estado) -> dict:
    return {"demo": est.demo, "fuente": est.fuente, "aviso": est.aviso,
            "actualizado": est.actualizado.isoformat() if est.actualizado else None,
            "dias": [_dia_a_json(f, p) for f, _, p in est.dias]}


def estado_demo(hoy: date | None = None) -> Estado:
    hoy = hoy or date.today()
    esc = ESCENARIOS.get(DEMO_ESCENARIO) or ESCENARIOS["alerta"]
    dias = tuple((hoy + timedelta(days=i), etiqueta_dia(hoy, i, hoy), p) for i, p in enumerate(esc.dias))
    return Estado(dias, True, "Demostración", None)


def leer_fuente():
    """JSON crudo desde FUENTE_DATOS (URL o ruta) o, si no hay, desde ESTADO_PATH. None si no hay nada configurado."""
    origen = FUENTE_DATOS or ESTADO_PATH
    if origen.startswith(("http://", "https://")):
        req = urllib.request.Request(origen, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.loads(r.read(1_000_000))
    if os.path.exists(origen):
        with open(origen, encoding="utf-8") as f:
            return json.load(f)
    if FUENTE_DATOS:
        raise OSError(f"No existe la fuente de datos configurada: {origen}")
    return None


def guardar_estado(data: dict, ruta: str | None = None) -> None:
    """Valida y guarda de forma atómica (varios workers de gunicorn comparten el archivo)."""
    ruta = ruta or ESTADO_PATH
    data = {**data, "actualizado": data.get("actualizado") or datetime.now(timezone.utc).isoformat()}
    parse_estado(data)
    carpeta = os.path.dirname(os.path.abspath(ruta))
    fd, tmp = tempfile.mkstemp(dir=carpeta, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, ruta)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


ESCENARIOS_PATH = os.environ.get("ESCENARIOS_PATH", os.path.join(os.path.dirname(os.path.abspath(__file__)), "escenarios.json"))


def cargar_catalogo() -> dict:
    """Catálogo {clave: {nombre, descripcion, fuente?, demo?, dias:[...]}} desde ESCENARIOS_PATH o, si no existe, los integrados."""
    if os.path.exists(ESCENARIOS_PATH):
        with open(ESCENARIOS_PATH, encoding="utf-8") as f:
            cat = json.load(f)
        if not isinstance(cat, dict):
            raise ValueError("El catálogo de escenarios debe ser un objeto {nombre: escenario}.")
        return cat
    return {k: {"nombre": e.nombre, "descripcion": e.descripcion, "demo": True,
                "dias": [_dia_a_json(None, p) for p in e.dias]} for k, e in ESCENARIOS.items()}


def estado_de_escenario(nombre: str, inicio: date | None = None, real: bool = False) -> dict:
    """Estado listo para guardar a partir de un caso del catálogo; las fechas se fijan al activarlo."""
    esc = cargar_catalogo().get(nombre)
    if not isinstance(esc, dict) or not isinstance(esc.get("dias"), list):
        raise KeyError(nombre)
    ini = inicio or date.today()
    return {"fuente": esc.get("fuente") or f"Escenario de prueba: {esc.get('nombre', nombre)}",
            "demo": False if real else bool(esc.get("demo", True)),
            "dias": [{**d, "fecha": (ini + timedelta(days=i)).isoformat()} for i, d in enumerate(esc["dias"])]}


_ULTIMO_BUENO: Estado | None = None


def obtener_estado(hoy: date | None = None) -> Estado:
    """Punto único de lectura. Si la fuente falla, devuelve el último estado válido con un aviso amable."""
    global _ULTIMO_BUENO
    hoy = hoy or date.today()
    try:
        crudo = leer_fuente()
        est = estado_demo(hoy) if crudo is None else parse_estado(crudo, hoy)
        _ULTIMO_BUENO = est
        return est
    except (OSError, ValueError) as e:  # incluye URLError, JSONDecodeError y valores fuera de rango
        log.warning("Fuente de datos no disponible o inválida: %s", e)
        if _ULTIMO_BUENO is not None:
            return replace(_ULTIMO_BUENO, aviso="No pudimos actualizar los datos: mostramos la última información válida.")
        raise EstadoNoDisponible("No pudimos obtener el pronóstico en este momento.") from e


# =====================================================================================
# 4c. PERFILES Y RECOMENDACIONES BREVES
# =====================================================================================
PERFILES = {"general": "General", "sensibles": "Grupos sensibles", "deporte": "Deporte al aire libre"}

_N95_CORTO = "Si debes salir, usa mascarilla N95 bien ajustada"
_CONSULTA = "Si tienes dificultad para respirar o mareos, consulta (Salud Responde: 600 360 7777)"

# ACCIONES[condición][perfil] = (frase directa, qué conviene hacer, qué evitar)
ACCIONES = {
    "Bueno": {
        "general": ("Buen día para tus actividades habituales.", ["Ventila tu vivienda", "Haz tus actividades al aire libre"], []),
        "sensibles": ("Sin restricciones por el aire; mantén tu rutina de cuidado.", ["Mantén tu tratamiento al día si tienes una enfermedad respiratoria o cardiovascular"], []),
        "deporte": ("Buenas condiciones para entrenar afuera.", ["Entrena al aire libre con normalidad"], []),
    },
    "Regular": {
        "general": ("Aire regular: sin episodio crítico, pero evita el ejercicio intenso cerca del tráfico.", ["Revisa el pronóstico antes de actividades largas al aire libre"], ["Ejercicio intenso en zonas de mucho tráfico"]),
        "sensibles": ("Si eres sensible, reduce los esfuerzos prolongados afuera.", ["Atiende síntomas como tos o falta de aire", "Mascarilla N95 solo si quieres reducir tu exposición en zonas de tráfico"], ["Esfuerzos prolongados al aire libre"]),
        "deporte": ("Puedes entrenar, pero lejos del tráfico.", ["Elige parques o rutas alejadas de las avenidas"], ["Ejercicio intenso junto al tráfico"]),
    },
    "Alerta": {
        "general": ("Alerta: baja la intensidad al aire libre y no uses leña.", ["Cierra puertas y ventanas en las horas de mayor contaminación", "Prefiere el transporte público"], ["Actividad física intensa al aire libre", "Calefactores a leña y quemas (prohibidos; el pellet está exceptuado)"]),
        "sensibles": ("Alerta: reduce el tiempo al aire libre y evita los esfuerzos.", [_CONSULTA, _N95_CORTO], ["Esfuerzos y largos períodos afuera"]),
        "deporte": ("Alerta: entrena bajo techo o con menos intensidad.", ["Entrena bajo techo o baja la intensidad"], ["Entrenamientos intensos al aire libre"]),
    },
    "Preemergencia": {
        "general": ("Preemergencia: reduce el tiempo afuera y no uses leña ni pellet.", ["Cierra puertas y ventanas; usa purificador con filtro HEPA si tienes", "Calefacciona con electricidad u otra fuente que no queme madera", "Respeta la restricción vehicular o usa transporte público"], ["Actividad física al aire libre", "Leña y pellet"]),
        "sensibles": ("Preemergencia: permanece en el interior todo lo posible.", ["Quédate en el interior", _CONSULTA.replace("consulta", "consulta de inmediato"), _N95_CORTO], ["Esfuerzos de cualquier tipo"]),
        "deporte": ("Preemergencia: evita entrenar al aire libre.", ["Si te mueves, que sea de baja intensidad y bajo techo"], ["Entrenar al aire libre"]),
    },
    "Emergencia": {
        "general": ("Emergencia: quédate en el interior y evita el esfuerzo innecesario.", ["Mantén puertas y ventanas cerradas; usa purificador HEPA si tienes", "Usa transporte público o no te desplaces si no es indispensable"], ["Esfuerzo físico que no sea necesario", "Leña y pellet"]),
        "sensibles": ("Emergencia: evita salir.", ["Mantente en un ambiente cerrado y limpio", _CONSULTA.replace("consulta", "consulta de inmediato"), "Si es indispensable salir, usa mascarilla N95 bien ajustada"], ["Salir de casa"]),
        "deporte": ("Emergencia: no entrenes al aire libre.", ["Pausa tu entrenamiento hasta que baje el nivel"], ["Todo entrenamiento al aire libre"]),
    },
}

VENT_EFECTO = {"Buena": "La atmósfera dispersa los contaminantes.",
               "Regular": "La dispersión es parcial.",
               "Mala": "Poca dispersión: los contaminantes se acumulan."}


def efecto_viento(v: float) -> str:
    """Traducción cualitativa (umbrales orientativos de esta interfaz, no del plan GEC)."""
    if v < 1.5:
        return "Poco viento: el aire se limpia poco."
    if v < 3.5:
        return "Viento moderado: ayuda en parte a limpiar el aire."
    return "Viento fuerte: ayuda a limpiar el aire."


# =====================================================================================
# 5. COMPONENTES VISUALES (Dash)
# =====================================================================================
CARD = {"border": "1px solid #dcdcdc", "borderRadius": "10px", "padding": "14px 16px", "background": "#ffffff"}
TITULO = {"margin": "0 0 8px 0", "fontSize": "18px"}


def comp_barra(valor: float, contaminante: str) -> "html.Div":
    """Barra con las 5 condiciones y un marcador en el valor previsto."""
    cortes = [getattr(u, contaminante) for u in reversed(UMBRALES)]  # Regular, Alerta, Preemergencia, Emergencia
    vmax = cortes[-1] * 1.25
    limites = [0, *cortes, vmax]
    segmentos = [html.Div(style={"flex": f"{limites[i + 1] - limites[i]} 1 0%", "background": ESTILO[c][0]})
                 for i, c in enumerate(CONDICIONES)]
    pos = min(max(valor, 0) / vmax, 1) * 100
    return html.Div([
        html.Div([html.Div("▼", style={"position": "absolute", "left": f"{pos}%", "top": "-17px", "transform": "translateX(-50%)",
                                       "fontSize": "14px", "lineHeight": "14px"}),
                  html.Div(segmentos, style={"display": "flex", "height": "12px", "borderRadius": "6px", "overflow": "hidden"})],
                 style={"position": "relative", "marginTop": "20px"}),
        html.Div([html.Span(f"{v:g}", style={"position": "absolute", "left": f"{v / vmax * 100}%", "transform": "translateX(-50%)"})
                  for v in cortes], style={"position": "relative", "height": "16px", "fontSize": "11px", "color": "#555", "marginTop": "2px"}),
    ])


def _bloque_pm(titulo: str, valor: float, contaminante: str, cond: str, es_det: bool):
    fondo, texto, _, _ = ESTILO[cond]
    return html.Div([
        html.Div(titulo, style={"fontSize": "13px", "color": "#555"}),
        html.Div([html.Span(f"{valor:g}", style={"fontSize": "40px", "fontWeight": "800", "lineHeight": "1.1"}),
                  html.Span(" µg/m³ · promedio 24 h", style={"fontSize": "12px", "color": "#555"})]),
        html.Span(cond, style={"background": fondo, "color": texto, "padding": "2px 10px", "borderRadius": "12px",
                                           "fontSize": "13px", "fontWeight": "600", "display": "inline-block", "marginTop": "2px"}),
        html.Span("  ← determina la condición" if es_det else "", style={"fontSize": "12px", "color": "#555"}),
        comp_barra(valor, contaminante),
    ], style={"flex": "1 1 260px", "background": "rgba(255,255,255,0.94)", "color": "#222", "borderRadius": "10px", "padding": "10px 14px"})


def _lista(items):
    return html.Ul([html.Li(t, style={"marginBottom": "5px"}) for t in items], style={"paddingLeft": "20px", "margin": "4px 0 10px 0", "fontSize": "14px"})


def _aviso(texto: str, fondo="#fff3cd", borde="#f0dc9a"):
    return html.Div(texto, style={"background": fondo, "border": f"1px solid {borde}", "borderRadius": "8px",
                                  "padding": "8px 12px", "fontSize": "13px", "marginBottom": "10px"})


def comp_vigencia(est: Estado, hoy: date | None = None, ahora: datetime | None = None) -> "html.Div":
    hoy, ahora = hoy or date.today(), ahora or datetime.now(timezone.utc)
    bloques = []
    if est.demo:
        bloques.append(_aviso("🧪 DATOS DE DEMOSTRACIÓN: no es un pronóstico oficial.", "#fff3cd", "#f0dc9a"))
    else:
        partes = []
        if est.fuente:
            partes.append(f"Fuente: {est.fuente}")
        if est.actualizado:
            partes.append("actualizado " + est.actualizado.astimezone(TZ_LOCAL).strftime("%d/%m %H:%M") + TZ_ETQ)
        if partes:
            bloques.append(html.Div(" · ".join(partes), style={"fontSize": "12px", "color": "#555", "marginBottom": "8px"}))
        if est.actualizado and ahora - est.actualizado > timedelta(hours=MAX_ANTIGUEDAD_H):
            bloques.append(_aviso(f"⏱️ Estos datos tienen más de {MAX_ANTIGUEDAD_H:g} horas y pueden no reflejar la situación actual."))
        if est.dias[0][0] < hoy:
            bloques.append(_aviso("📅 El primer día del pronóstico ya pasó: esperando una actualización."))
    if est.aviso:
        bloques.append(_aviso("ℹ️ " + est.aviso, "#e8f1fb", "#b9d3ee"))
    return html.Div(bloques)


def comp_tarjetas_dias(est: Estado, idx: int) -> "html.Div":
    if len(est.dias) < 2:
        return html.Div()
    tarjetas = []
    for i, (_, etq, p) in enumerate(est.dias):
        c = clasificar(p.pm10, p.pm25).condicion
        fondo, texto, emoji, _ = ESTILO[c]
        sel = i == idx
        tarjetas.append(html.Button([
            html.Div(etq, style={"fontSize": "12px"}),
            html.Div(f"{emoji} {c}", style={"fontWeight": "700", "fontSize": "15px"}),
            html.Div(f"MP2,5 {p.pm25:g} · MP10 {p.pm10:g}", style={"fontSize": "11px"}),
        ], id={"type": "dia", "index": i}, n_clicks=0, className="dia", title=f"Ver {etq}",
            style={"background": fondo, "color": texto, "border": "3px solid #222" if sel else "3px solid transparent",
                   "boxShadow": "0 2px 6px rgba(0,0,0,.25)" if sel else "none"}, **{"aria-pressed": str(sel).lower()}))
    return html.Div(tarjetas, className="dias")


def comp_hero(clas: Clasificacion, p: Pronostico, etiqueta: str, perfil: str) -> "html.Div":
    """Franja principal: condición y frase del perfil a la izquierda; concentraciones (siempre visibles) a la derecha."""
    fondo, texto, emoji, _ = ESTILO[clas.condicion]
    frase = ACCIONES[clas.condicion][perfil][0]
    u = next((x for x in UMBRALES if x.condicion == clas.condicion), None)
    icap = f"ICAP ≥ {u.icap}" if u else f"ICAP < {UMBRALES[-1].icap}"
    return html.Div([
        html.Div([
            html.Div(f"CALIDAD DEL AIRE PREVISTA · {etiqueta.upper()}", style={"fontSize": "12px", "letterSpacing": "1px", "opacity": "0.9"}),
            html.Div(f"{emoji} {clas.condicion.upper()}", className="hero-cond", style={"fontSize": "40px", "fontWeight": "800", "lineHeight": "1.15"}),
            html.Div(frase, style={"margin": "6px 0 8px 0", "fontSize": "18px", "fontWeight": "600"}),
            html.Div(f"{icap} · La condición es la más desfavorable de los dos contaminantes: {clas.determinante}.",
                     style={"fontSize": "12px", "opacity": "0.95"}),
        ], style={"flex": "1 1 300px"}),
        html.Div([_bloque_pm("MP2,5 (partículas finas)", p.pm25, "pm25", clas.cond_pm25, clas.determinante in ("PM2,5", "PM10 y PM2,5")),
                  _bloque_pm("MP10", p.pm10, "pm10", clas.cond_pm10, clas.determinante in ("PM10", "PM10 y PM2,5"))],
                 style={"flex": "2 1 480px", "display": "flex", "gap": "12px", "flexWrap": "wrap", "alignItems": "stretch"}),
    ], style={"background": fondo, "color": texto, "borderRadius": "12px", "padding": "16px 18px", "marginBottom": "14px",
              "display": "flex", "gap": "18px", "flexWrap": "wrap", "alignItems": "center"})


def comp_acciones(cond: str, perfil: str, fecha: date) -> "html.Div":
    _, hacer, evitar = ACCIONES[cond][perfil]
    cols = [html.Div([html.Div("Conviene", style={"fontWeight": "700", "fontSize": "16px"}), _lista(hacer)], style={"flex": "1 1 260px"})]
    if evitar:
        cols.append(html.Div([html.Div("Evita", style={"fontWeight": "700", "fontSize": "16px"}), _lista(evitar)], style={"flex": "1 1 260px"}))
    extra = []
    if perfil == "sensibles":
        extra.append(html.Div(f"Incluye a: {GRUPOS_SENSIBLES}.", style={"fontSize": "12px", "color": "#555", "marginTop": "2px"}))
    if not en_periodo_gec(fecha) and cond in ("Alerta", "Preemergencia", "Emergencia"):
        extra.append(_aviso("Esta fecha está fuera del período de Gestión de Episodios Críticos (1 de mayo al 31 de agosto). Fuera de ese "
                            "período el Plan Operacional no activa estas medidas automáticamente: la Delegación Presidencial informa a la "
                            "ciudadanía. Las recomendaciones de salud siguen siendo válidas.", "#e8f1fb", "#b9d3ee"))
    return html.Div([html.H3(f"Para ti: {PERFILES[perfil].lower()}", style=TITULO),
                     html.Div(cols, style={"display": "flex", "gap": "20px", "flexWrap": "wrap"}), *extra], style=CARD)


def _tile(icono_valor: str, efecto: str = "", fondo: str = "#f2f4f6", color: str = "#222"):
    return html.Div([html.Div(icono_valor, style={"fontWeight": "700", "fontSize": "15px"}),
                     html.Div(efecto, style={"fontSize": "12px", "marginTop": "2px"}) if efecto else None],
                    className="tile", style={"background": fondo, "color": color})


def comp_meteo(m: Meteo) -> "html.Div":
    vent = {"Buena": ("#2e9e5b", "#fff"), "Regular": ("#f2c230", "#222"), "Mala": ("#d64545", "#fff")}[m.ventilacion]
    tiles = [_tile(f"🌡️ {m.t_min:.0f}° / {m.t_max:.0f}°C"),
             _tile(f"💨 Viento {m.viento_dir} {m.viento_ms:.1f} m/s ({m.viento_ms * 3.6:.0f} km/h)", efecto_viento(m.viento_ms)),
             _tile(f"Ventilación {m.ventilacion.lower()}", VENT_EFECTO[m.ventilacion], *vent)]
    if m.prob_lluvia >= 50:
        tiles.append(_tile(f"☔ Lluvia {m.prob_lluvia:.0f}%", "La lluvia ayuda a limpiar el aire."))
    elif m.prob_lluvia > 0:
        tiles.append(_tile(f"☔ Lluvia {m.prob_lluvia:.0f}%"))
    if m.inversion:
        tiles.append(_tile("🌫️ Inversión térmica", "El aire frío queda atrapado bajo una capa más cálida: los contaminantes se acumulan.", "#5b6770", "#fff"))
    return html.Div([
        html.H3("Cómo está el tiempo y qué significa", style=TITULO),
        html.Div([html.Span(CIELOS[m.cielo], style={"fontSize": "36px", "marginRight": "10px"}),
                  html.Span(m.cielo, style={"fontSize": "20px", "fontWeight": "700"})], style={"marginBottom": "8px"}),
        html.Div(tiles, className="tiles"),
        html.P(describir_meteo(m), style={"margin": "6px 0 0 0", "fontSize": "14px"}),
    ], style=CARD)


def comp_tabla_umbrales(activa: str) -> "html.Div":
    filas = [("Bueno", f"< {UMBRALES[-1].icap}", f"< {UMBRALES[-1].pm10:g}", f"< {UMBRALES[-1].pm25:g}")]
    filas += [(u.condicion, f"≥ {u.icap}", f"≥ {u.pm10:g}", f"≥ {u.pm25:g}") for u in reversed(UMBRALES)]
    celda = {"padding": "5px 10px", "borderBottom": "1px solid #e4e4e4", "fontSize": "13px"}
    rows = []
    for cond, icap, p10, p25 in filas:
        est = {**celda, "whiteSpace": "nowrap", "fontWeight": "700" if cond == activa else "400", "background": "#f6f6f6" if cond == activa else "#fff"}
        rows.append(html.Tr([html.Td(f"{ESTILO[cond][2]} {cond}" + (" ◀" if cond == activa else ""), style={**est, "background": ESTILO[cond][0], "color": ESTILO[cond][1]}), html.Td(icap, style=est), html.Td(p10, style=est), html.Td(p25, style=est)]))
    cab = html.Tr([html.Th(t, style={**celda, "textAlign": "left", "background": "#f0f0f0"})
                   for t in ("Condición", "ICAP", "MP10 · 24 h [µg/m³]", "MP2,5 · 24 h [µg/m³]")])
    return html.Div([
        html.Div(html.Table([html.Thead(cab), html.Tbody(rows)], style={"borderCollapse": "collapse", "width": "100%", "maxWidth": "640px"}),
                 style={"overflowX": "auto"}),
        html.P("Cada contaminante alcanza la condición cuyo umbral iguala o supera; la condición final es la más desfavorable de los dos. "
               "Los umbrales de Alerta, Preemergencia y Emergencia coinciden con el Cuadro 1 del Plan Operacional GEC 2026 de la RM.",
               style={"fontSize": "12px", "color": "#555", "margin": "8px 0 0 0"}),
    ])


def _celda(card, orden: int):
    """Celda de la grilla; `orden` define la secuencia en pantallas angostas (una columna)."""
    return html.Div(card, style={"order": orden, "minWidth": 0})


def comp_panel_autoridad(cond: str) -> "html.Div":
    return html.Div([html.H3(f"Medidas de la autoridad · {cond}", style=TITULO), _lista(MEDIDAS[cond]["autoridad"])], style=CARD)


def comp_panel_recomendaciones(cond: str) -> "html.Div":
    todas = []
    for grupo, items in MEDIDAS[cond]["personas"].items():
        icono = {"Todas las personas": "👥", "Grupos sensibles": "🧒", "Mascarilla": "😷"}[grupo]
        todas += [html.Div(f"{icono} {grupo}", style={"fontWeight": "700", "fontSize": "14px"}), _lista(items)]
    return html.Div([html.H3("Recomendaciones por grupo", style=TITULO), *todas], style=CARD)


def comp_panel_umbrales(cond: str) -> "html.Div":
    return html.Div([html.H3("¿Cómo se clasifica?", style=TITULO), comp_tabla_umbrales(cond)], style=CARD)


def comp_panel_fuentes() -> "html.Div":
    return html.Div([html.H3("Fuentes y notas", style=TITULO), html.P(NOTA_FUENTES, style={"fontSize": "12px", "color": "#555", "margin": "0"})], style=CARD)


def comp_error(mensaje: str) -> "html.Div":
    return html.Div([
        html.Div("⚠️ " + mensaje, style={"fontWeight": "700", "marginBottom": "4px"}),
        html.Div("Intenta de nuevo en unos minutos. Mientras tanto puedes consultar la información oficial en sinca.mma.gob.cl y airerm.mma.gob.cl.",
                 style={"fontSize": "14px"}),
    ], style={"background": "#fdecea", "border": "1px solid #f5b5ae", "borderRadius": "8px", "padding": "12px 14px"})


def construir_vista(estado: dict | None, dia, perfil: str | None, hoy: date | None = None, ahora: datetime | None = None):
    """(vigencia, tarjetas de días, cuerpo) a partir del estado externo ya leído. Nunca lanza errores técnicos al usuario."""
    hoy = hoy or date.today()
    vacio = html.Div()
    if estado is None:
        return vacio, vacio, html.Div("Cargando la calidad del aire…", style={"color": "#555", "padding": "12px 0"})
    if "error" in estado:
        return vacio, vacio, comp_error(str(estado["error"]))
    perfil = perfil if perfil in PERFILES else "general"
    try:
        est = parse_estado(estado, hoy)
        i = min(max(int(dia or 0), 0), len(est.dias) - 1)
        fecha, etiqueta, pron = est.dias[i]
        clas = clasificar(pron.pm10, pron.pm25)
    except (ValueError, TypeError):
        return vacio, vacio, comp_error("Los datos recibidos no son válidos.")
    c = clas.condicion
    from mapa_estaciones import comp_mapa_estaciones

    cuerpo = html.Div([
        comp_hero(clas, pron, etiqueta, perfil),
        html.Div([
            html.Div([_celda(comp_acciones(c, perfil, fecha), 1), _celda(comp_panel_umbrales(c), 5)], className="col"),
            html.Div([_celda(comp_meteo(pron.meteo), 2), _celda(comp_panel_recomendaciones(c), 4)], className="col"),
            html.Div([_celda(comp_panel_autoridad(c), 3), _celda(comp_panel_fuentes(), 6)], className="col"),
        ], className="app-grid"),
        html.Div(comp_mapa_estaciones(pron.pm10, pron.pm25), style={"marginTop": "14px"}),
    ])
    return comp_vigencia(est, hoy, ahora), comp_tarjetas_dias(est, i), cuerpo


# =====================================================================================
# 6. APLICACIÓN
# =====================================================================================
CSS = """
body{margin:0;background:#eef1f4}
.app{font-family:system-ui,-apple-system,Segoe UI,sans-serif;max-width:1680px;margin:0 auto;padding:12px 16px;color:#222;box-sizing:border-box}
.topbar{display:flex;gap:16px;flex-wrap:wrap;align-items:flex-end;justify-content:space-between;margin-bottom:8px}
.topbar h1{margin:6px 0 4px;font-size:24px}
.seg{display:flex;gap:6px;flex-wrap:wrap}
.seg label{display:inline-flex;align-items:center;padding:8px 14px;border-radius:20px;border:1px solid #c9d0d6;background:#fff;cursor:pointer;font-size:14px}
.seg label:has(input:checked){background:#222;color:#fff;border-color:#222}
.seg input{position:absolute;opacity:0;width:0;height:0}
.dias{display:flex;gap:10px;overflow-x:auto;padding:2px 2px 8px;margin-bottom:6px}
.dia{flex:1 0 150px;text-align:left;border-radius:10px;padding:8px 12px;cursor:pointer;font-family:inherit}
.app-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(340px,1fr));gap:14px;align-items:start}
.col{display:contents}
@media (min-width:1100px){
  .app-grid{grid-template-columns:minmax(280px,1fr) minmax(340px,1.2fr) minmax(280px,1fr)}
  .col{display:flex;flex-direction:column;gap:14px;min-width:0}
}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:8px;margin-bottom:6px}
.tile{border-radius:10px;padding:8px 12px}
@media (max-width:600px){.hero-cond{font-size:30px !important}.topbar h1{font-size:20px}}
"""


def build_layout():
    return html.Div([
        dcc.Store(id="estado"), dcc.Store(id="dia-sel", data=0),
        dcc.Interval(id="refresco", interval=REFRESCO_S * 1000),
        html.Div([
            html.Div([html.H1("Calidad del aire · Región Metropolitana"), html.Div(id="vigencia")], style={"flex": "1 1 360px"}),
            html.Div([html.Div("Ver recomendaciones para:", style={"fontSize": "12px", "fontWeight": "600", "marginBottom": "4px"}),
                      dcc.RadioItems(id="perfil", options=[{"label": v, "value": k} for k, v in PERFILES.items()], value="general",
                                     className="seg", persistence=True, persistence_type="local")]),
        ], className="topbar"),
        html.Div(id="dias"),
        html.Div("Cargando la calidad del aire…", id="vista", style={"color": "#555"}),
    ], className="app")


def crear_app():
    if Dash is None:
        raise SystemExit("Falta Dash. Instálalo con:  pip install -r requirements.txt")
    from flask import jsonify, request

    app = Dash(__name__, title="Calidad del aire · Región Metropolitana")
    app.index_string = ("<!DOCTYPE html><html lang=\"es\"><head>{%metas%}<title>{%title%}</title>{%favicon%}{%css%}"
                        f"<style>{CSS}</style></head><body>{{%app_entry%}}<footer>{{%config%}}{{%scripts%}}{{%renderer%}}</footer></body></html>")
    app.layout = build_layout()
    server = app.server
    server.config["MAX_CONTENT_LENGTH"] = 1_000_000

    @server.get("/api/estado")
    def _api_estado():
        try:
            resp, codigo = jsonify(estado_a_json(obtener_estado())), 200
        except EstadoNoDisponible as e:
            resp, codigo = jsonify({"error": str(e)}), 503
        resp.status_code = codigo
        resp.headers["Cache-Control"] = "no-store"
        return resp

    def _rechazo():
        """None si la petición puede modificar el estado; si no, la respuesta de error."""
        if not TOKEN_ACTUALIZACION:
            return jsonify(error="La actualización externa está deshabilitada."), 403
        if not hmac.compare_digest(request.headers.get("Authorization", "").encode(), f"Bearer {TOKEN_ACTUALIZACION}".encode()):
            return jsonify(error="No autorizado."), 401
        if FUENTE_DATOS:
            return jsonify(error="La fuente se configura con FUENTE_DATOS; esta app no la sobrescribe."), 409
        return None

    def _guardar(data):
        try:
            guardar_estado(data)
        except (ValueError, TypeError, AttributeError) as e:
            return jsonify(error=str(e)), 400
        except OSError:
            log.exception("No se pudo guardar el estado")
            return jsonify(error="No se pudo guardar el estado."), 500
        return jsonify(ok=True)

    @server.post("/api/estado")
    def _api_actualizar():
        return _rechazo() or _guardar(request.get_json(silent=True))

    @server.get("/api/escenarios")
    def _api_escenarios():
        try:
            cat = cargar_catalogo()
        except (OSError, ValueError):
            log.exception("Catálogo de escenarios inválido")
            return jsonify(error="No se pudo leer el catálogo de escenarios."), 500
        return jsonify({k: {"nombre": v.get("nombre", k), "descripcion": v.get("descripcion", ""), "dias": len(v.get("dias", []))}
                        for k, v in cat.items() if isinstance(v, dict)})

    @server.post("/api/escenarios/<nombre>")
    def _api_activar(nombre):
        rechazo = _rechazo()
        if rechazo:
            return rechazo
        try:
            inicio = date.fromisoformat(request.args["inicio"]) if request.args.get("inicio") else None
            data = estado_de_escenario(nombre, inicio, request.args.get("real", "").lower() in ("1", "true", "si"))
        except KeyError:
            return jsonify(error=f"No existe el escenario '{nombre}'."), 404
        except (OSError, ValueError):
            return jsonify(error="Escenario o fecha de inicio inválidos."), 400
        return _guardar(data)

    @app.callback(Output("estado", "data"), Input("refresco", "n_intervals"))
    def _cargar(_):
        try:
            return estado_a_json(obtener_estado())
        except EstadoNoDisponible as e:
            return {"error": str(e)}

    @app.callback(Output("dia-sel", "data"), Input({"type": "dia", "index": ALL}, "n_clicks"), prevent_initial_call=True)
    def _elegir_dia(clicks):
        t = ctx.triggered_id
        if not any(clicks or []) or not isinstance(t, dict):
            raise PreventUpdate
        return t["index"]

    @app.callback(Output("vigencia", "children"), Output("dias", "children"), Output("vista", "children"),
                  Input("estado", "data"), Input("dia-sel", "data"), Input("perfil", "value"))
    def _vista(estado, dia, perfil):
        return construir_vista(estado, dia, perfil)

    return app


# Para gunicorn:  gunicorn prototipo_calidad_aire:server
app = crear_app() if Dash is not None else None
server = app.server if app is not None else None


def main():
    app_ = app or crear_app()
    app_.run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "8050")), debug=False)


if __name__ == "__main__":
    main()

"""Calidad del aire prevista, meteorología y medidas (Región Metropolitana)."""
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
    from dash import ALL, Dash, Input, Output, State, ctx, dcc, html
    from dash.exceptions import PreventUpdate
except ImportError:
    ALL = Dash = Input = Output = State = ctx = dcc = html = None

    class PreventUpdate(Exception):
        pass

from src.paths import ASSETS as ASSETS_DIR
from src.paths import ESCENARIOS_JSON, ESTADO_JSON
from src.ui.mascota import comp_mascota_reactiva

# =====================================================================================
# 1. CLASIFICACIÓN (lógica pura, sin interfaz)
# =====================================================================================
CONDICIONES = ("Bueno", "Regular", "Alerta", "Preemergencia", "Emergencia")


@dataclass(frozen=True)
class Umbral:
    condicion: str
    pm10: float
    pm25: float
    icap: int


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
    determinante: str


def _validar_conc(valor, nombre: str) -> float:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor):
        raise ValueError(f"{nombre}: ingresa un número.")
    if not 0 <= valor <= 2000:
        raise ValueError(f"{nombre} debe estar entre 0 y 2000 µg/m³ (recibido {valor:g}).")
    return float(valor)


def categoria_de(valor: float, contaminante: str) -> str:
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
    return 5 <= d.month <= 8


ESTILO = {
    "Bueno": ("#2e9e5b", "#ffffff", "", "Concentraciones bajo los niveles de la norma de 24 horas. Puedes hacer tus actividades habituales."),
    "Regular": ("#f2c230", "#222222", "", "Concentraciones sobre el nivel de la norma de 24 horas, sin episodio crítico declarado. Algunas personas sensibles pueden notar molestias."),
    "Alerta": ("#f28c28", "#222222", "", "Episodio crítico (nivel 1). La contaminación puede afectar la salud, sobre todo de los grupos sensibles."),
    "Preemergencia": ("#d64545", "#ffffff", "", "Episodio crítico (nivel 2). Contaminación alta: se aplican medidas más estrictas y se recomienda reducir la exposición."),
    "Emergencia": ("#7b1f4b", "#ffffff", "", "Episodio crítico (nivel 3, el más alto). Contaminación muy alta: máxima precaución y restricción de actividades."),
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
    humedad: float
    prob_lluvia: float
    inversion: bool
    ventilacion: str


@dataclass(frozen=True)
class Pronostico:
    pm10: float
    pm25: float
    meteo: Meteo


def describir_meteo(m: Meteo) -> str:
    partes = [
        f"{m.cielo}, mínima {m.t_min:.0f} °C y máxima {m.t_max:.0f} °C.",
        f"Viento del {m.viento_dir} a {m.viento_ms:.1f} m/s ({m.viento_ms * 3.6:.0f} km/h), humedad {m.humedad:.0f} %.",
    ]
    if m.prob_lluvia >= 50:
        partes.append(f"Probabilidad de precipitación de {m.prob_lluvia:.0f} %: la lluvia ayuda a limpiar el aire.")
    elif m.prob_lluvia > 0:
        partes.append(f"Probabilidad de precipitación de {m.prob_lluvia:.0f} %.")
    if m.inversion:
        partes.append("Hay inversión térmica: el aire frío queda atrapado bajo una capa más cálida y los contaminantes se acumulan cerca del suelo.")
    partes.append({
        "Buena": "Buena ventilación: la atmósfera dispersa los contaminantes.",
        "Regular": "Ventilación regular: la dispersión es parcial.",
        "Mala": "Mala ventilación: hay poca dispersión y los contaminantes tienden a acumularse.",
    }[m.ventilacion])
    return " ".join(partes)


def validar_meteo(m: Meteo) -> None:
    if m.cielo not in CIELOS:
        raise ValueError("Cielo no reconocido.")
    if m.viento_dir not in DIRECCIONES:
        raise ValueError("Dirección del viento no reconocida.")
    if m.ventilacion not in VENTILACION:
        raise ValueError("Ventilación no reconocida.")
    for nombre, v, lo, hi in (
        ("Temperatura mínima", m.t_min, -30, 50),
        ("Temperatura máxima", m.t_max, -30, 50),
        ("Viento", m.viento_ms, 0, 40),
        ("Humedad", m.humedad, 0, 100),
        ("Probabilidad de lluvia", m.prob_lluvia, 0, 100),
    ):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise ValueError(f"{nombre}: ingresa un número.")
        if not lo <= v <= hi:
            raise ValueError(f"{nombre} debe estar entre {lo} y {hi} (recibido {v:g}).")
    if m.t_min > m.t_max:
        raise ValueError("La temperatura mínima no puede superar a la máxima.")


def pronostico_manual(d: dict) -> Pronostico:
    pm10, pm25 = _validar_conc(d.get("pm10"), "PM10"), _validar_conc(d.get("pm25"), "PM2,5")
    meteo = Meteo(
        cielo=d.get("cielo"),
        t_min=d.get("tmin"),
        t_max=d.get("tmax"),
        viento_ms=d.get("viento"),
        viento_dir=d.get("dir"),
        humedad=d.get("hum"),
        prob_lluvia=d.get("lluvia"),
        inversion=bool(d.get("inversion")),
        ventilacion=d.get("vent"),
    )
    validar_meteo(meteo)
    clasificar(pm10, pm25)
    return Pronostico(pm10, pm25, meteo)


# =====================================================================================
# 3. MEDIDAS POR CONDICIÓN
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
            "Todas las personas": [
                "Puedes hacer tus actividades habituales, incluida la actividad física al aire libre.",
                "Es un buen momento para ventilar tu vivienda.",
            ],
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
            "Todas las personas": [
                "Puedes hacer tus actividades habituales; evita el ejercicio intenso en zonas de mucho tráfico.",
                "Revisa el pronóstico antes de planificar actividades largas al aire libre.",
            ],
            "Grupos sensibles": [
                f"Si perteneces a un grupo sensible ({GRUPOS_SENSIBLES}), reduce los esfuerzos prolongados al aire libre y atiende síntomas como tos o falta de aire."
            ],
            "Mascarilla": [
                f"No es necesaria para la mayoría. Si quieres reducir tu exposición en zonas de mucho tráfico, usa {_N95}."
            ],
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
            "Todas las personas": [
                "Evita la actividad física intensa al aire libre; si entrenas, hazlo bajo techo o con menos intensidad.",
                "No uses calefactores a leña (está prohibido, salvo pellet) ni hagas quemas.",
                "Cierra puertas y ventanas en las horas de mayor contaminación.",
                "Si puedes, prefiere el transporte público y evita usar el auto.",
            ],
            "Grupos sensibles": [
                f"{GRUPOS_SENSIBLES.capitalize()}: reduce el tiempo al aire libre y evita los esfuerzos.",
                "Si tienes dificultad para respirar o mareos, consulta a un servicio de salud (Salud Responde: 600 360 7777).",
            ],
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
            "Todas las personas": [
                "Evita la actividad física al aire libre; si necesitas moverte, que sea de baja intensidad y bajo techo.",
                "Cierra puertas y ventanas en las horas de mayor contaminación; si tienes purificador con filtro HEPA, úsalo.",
                "No uses leña ni pellet: calefacciona con electricidad u otra fuente que no queme madera.",
                "Respeta la restricción vehicular o, mejor, usa transporte público.",
            ],
            "Grupos sensibles": [
                f"{GRUPOS_SENSIBLES.capitalize()}: permanece en el interior todo lo posible y evita esfuerzos.",
                "Si tienes dificultad para respirar o mareos, consulta de inmediato (Salud Responde: 600 360 7777).",
            ],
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
            "Todas las personas": [
                "Permanece en el interior y evita todo esfuerzo físico que no sea necesario.",
                "Mantén puertas y ventanas cerradas; si tienes purificador con filtro HEPA, úsalo.",
                "No uses leña ni pellet. Usa transporte público o evita desplazarte si no es indispensable.",
            ],
            "Grupos sensibles": [
                f"{GRUPOS_SENSIBLES.capitalize()}: evita salir y mantente en un ambiente cerrado y limpio.",
                "Si tienes dificultad para respirar o mareos, consulta de inmediato (Salud Responde: 600 360 7777).",
            ],
            "Mascarilla": [f"Sal solo si es necesario y, en ese caso, usa {_N95}."],
        },
    },
}

NOTA_FUENTES = (
    "Resumen informativo basado en el Plan Operacional de Gestión de Episodios Críticos 2026 (SEREMI del Medio Ambiente RM), "
    "las declaraciones de episodios de 2026 y recomendaciones del Minsal y el Mineduc. Información oficial: sinca.mma.gob.cl y airerm.mma.gob.cl."
)


# =====================================================================================
# 4. PRONÓSTICOS DE DEMOSTRACIÓN
# =====================================================================================
def _m(cielo, tmin, tmax, v, d, h, ll, inv, vent):
    return Meteo(cielo, tmin, tmax, v, d, h, ll, inv, vent)


@dataclass(frozen=True)
class Escenario:
    nombre: str
    descripcion: str
    dias: tuple


ESCENARIOS = {
    "verano": Escenario(
        "Verano despejado",
        "Días cálidos con buena ventilación.",
        (
            Pronostico(48, 15, _m("Despejado", 16, 31, 4.5, "SO", 35, 0, False, "Buena")),
            Pronostico(52, 17, _m("Despejado", 16, 32, 4.0, "SO", 32, 0, False, "Buena")),
            Pronostico(44, 13, _m("Parcialmente nublado", 15, 29, 5.0, "S", 40, 5, False, "Buena")),
        ),
    ),
    "otono": Escenario(
        "Otoño con ventilación regular",
        "La concentración sube y pasa a nivel Regular.",
        (
            Pronostico(105, 38, _m("Despejado", 8, 22, 2.5, "SO", 50, 0, False, "Regular")),
            Pronostico(135, 52, _m("Despejado", 7, 21, 1.8, "O", 55, 0, True, "Regular")),
            Pronostico(128, 55, _m("Parcialmente nublado", 8, 20, 2.0, "SO", 58, 10, True, "Regular")),
        ),
    ),
    "alerta": Escenario(
        "Invierno: episodio de Alerta",
        "Un episodio que se instala y se mantiene dos días.",
        (
            Pronostico(150, 70, _m("Despejado", 4, 15, 1.5, "NE", 65, 0, True, "Regular")),
            Pronostico(190, 88, _m("Despejado", 3, 14, 1.0, "NE", 70, 0, True, "Mala")),
            Pronostico(160, 95, _m("Nublado", 5, 13, 1.2, "O", 78, 20, True, "Mala")),
        ),
    ),
    "preemergencia": Escenario(
        "Invierno: episodio de Preemergencia",
        "Mala ventilación sostenida; el PM2,5 determina el nivel.",
        (
            Pronostico(200, 85, _m("Despejado", 2, 14, 1.0, "NE", 68, 0, True, "Mala")),
            Pronostico(260, 125, _m("Despejado", 1, 13, 0.8, "N", 72, 0, True, "Mala")),
            Pronostico(170, 112, _m("Nublado", 4, 12, 1.4, "O", 80, 30, True, "Mala")),
        ),
    ),
    "emergencia": Escenario(
        "Invierno: episodio de Emergencia",
        "Caso extremo con inversión térmica muy marcada.",
        (
            Pronostico(250, 120, _m("Despejado", 0, 13, 0.7, "N", 74, 0, True, "Mala")),
            Pronostico(345, 185, _m("Despejado", -1, 12, 0.5, "N", 76, 0, True, "Mala")),
            Pronostico(235, 108, _m("Parcialmente nublado", 2, 12, 1.0, "NO", 79, 10, True, "Mala")),
        ),
    ),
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
# 4b. CAPA DE DATOS EXTERNA
# =====================================================================================
log = logging.getLogger("calidad_aire")
try:
    from src.dominio import interpretacion as interp
except ImportError:
    interp = None

FUENTE_DATOS = os.environ.get("FUENTE_DATOS", "").strip()
ESTADO_PATH = str(ESTADO_JSON)  # src/paths.py (admite ESTADO_PATH en el entorno)
TOKEN_ACTUALIZACION = os.environ.get("TOKEN_ACTUALIZACION", "")
MAX_ANTIGUEDAD_H = float(os.environ.get("MAX_ANTIGUEDAD_HORAS", "12"))
REFRESCO_S = max(30, int(os.environ.get("REFRESCO_SEGUNDOS", "300")))
DEMO_ESCENARIO = os.environ.get("DEMO_ESCENARIO", "alerta")

try:
    from zoneinfo import ZoneInfo
    TZ_LOCAL, TZ_ETQ = ZoneInfo("America/Santiago"), ""
except Exception:
    TZ_LOCAL, TZ_ETQ = timezone.utc, " UTC"


def hoy_local() -> date:
    return datetime.now(TZ_LOCAL).date()


class EstadoNoDisponible(Exception):
    """No hay datos vigentes ni un último estado válido para mostrar."""


@dataclass(frozen=True)
class Estado:
    dias: tuple
    demo: bool
    fuente: str
    actualizado: datetime | None
    aviso: str | None = None


def parse_estado(data, hoy: date | None = None) -> Estado:
    hoy = hoy or hoy_local()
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
    return {
        **d,
        "pm10": p.pm10,
        "pm25": p.pm25,
        "cielo": p.meteo.cielo,
        "tmin": p.meteo.t_min,
        "tmax": p.meteo.t_max,
        "viento": p.meteo.viento_ms,
        "dir": p.meteo.viento_dir,
        "hum": p.meteo.humedad,
        "lluvia": p.meteo.prob_lluvia,
        "vent": p.meteo.ventilacion,
        "inversion": p.meteo.inversion,
    }


def estado_a_json(est: Estado) -> dict:
    return {
        "demo": est.demo,
        "fuente": est.fuente,
        "aviso": est.aviso,
        "actualizado": est.actualizado.isoformat() if est.actualizado else None,
        "dias": [_dia_a_json(f, p) for f, _, p in est.dias],
    }


def estado_demo(hoy: date | None = None) -> Estado:
    hoy = hoy or hoy_local()
    esc = ESCENARIOS.get(DEMO_ESCENARIO) or ESCENARIOS["alerta"]
    dias = tuple((hoy + timedelta(days=i), etiqueta_dia(hoy, i, hoy), p) for i, p in enumerate(esc.dias))
    return Estado(dias, True, "Demostración", None)


def leer_fuente():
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


ESCENARIOS_PATH = str(ESCENARIOS_JSON)  # src/paths.py (admite ESCENARIOS_PATH en el entorno)


def cargar_catalogo() -> dict:
    if os.path.exists(ESCENARIOS_PATH):
        with open(ESCENARIOS_PATH, encoding="utf-8") as f:
            cat = json.load(f)
        if not isinstance(cat, dict):
            raise ValueError("El catálogo de escenarios debe ser un objeto {nombre: escenario}.")
        return cat
    return {
        k: {
            "nombre": e.nombre,
            "descripcion": e.descripcion,
            "demo": True,
            "dias": [_dia_a_json(None, p) for p in e.dias],
        }
        for k, e in ESCENARIOS.items()
    }


def estado_de_escenario(nombre: str, inicio: date | None = None, real: bool = False) -> dict:
    esc = cargar_catalogo().get(nombre)
    if not isinstance(esc, dict) or not isinstance(esc.get("dias"), list):
        raise KeyError(nombre)
    ini = inicio or hoy_local()
    return {
        "fuente": esc.get("fuente") or f"Escenario de prueba: {esc.get('nombre', nombre)}",
        "demo": False if real else bool(esc.get("demo", True)),
        "dias": [{**d, "fecha": (ini + timedelta(days=i)).isoformat()} for i, d in enumerate(esc["dias"])],
    }


_ULTIMO_BUENO: Estado | None = None


def obtener_estado(hoy: date | None = None) -> Estado:
    global _ULTIMO_BUENO
    hoy = hoy or hoy_local()
    try:
        crudo = leer_fuente()
        est = estado_demo(hoy) if crudo is None else parse_estado(crudo, hoy)
        _ULTIMO_BUENO = est
        return est
    except (OSError, ValueError) as e:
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

VENT_EFECTO = {
    "Buena": "La atmósfera dispersa los contaminantes.",
    "Regular": "La dispersión es parcial.",
    "Mala": "Poca dispersión: los contaminantes se acumulan.",
}


def efecto_viento(v: float) -> str:
    if v < 1.5:
        return "Poco viento: el aire se limpia poco."
    if v < 3.5:
        return "Viento moderado: ayuda en parte a limpiar el aire."
    return "Viento fuerte: ayuda a limpiar el aire."


# =====================================================================================
# 5. COMPONENTES VISUALES (Dash)
# =====================================================================================
def _c(cond: str) -> str:
    return f"c-{cond.lower()}"


VENT_COND = {"Buena": "Bueno", "Regular": "Regular", "Mala": "Preemergencia"}


def comp_barra(valor: float, contaminante: str) -> "html.Div":
    cortes = [getattr(u, contaminante) for u in reversed(UMBRALES)]
    vmax = cortes[-1] * 1.25
    limites = [0, *cortes, vmax]
    segmentos = [
        html.Div(className=f"bl-bar-seg {_c(c)}", style={"--w": f"{limites[k + 1] - limites[k]:g}"})
        for k, c in enumerate(CONDICIONES)
    ]
    pos = min(max(valor, 0) / vmax, 1) * 100
    return html.Div(
        [
            html.Div(className="bl-bar-marker", style={"--pos": f"{pos:.1f}%"}),
            html.Div(segmentos, className="bl-bar-track"),
            html.Div([html.Span(f"{v:g}", style={"--x": f"{v / vmax * 100:.1f}%"}) for v in cortes], className="bl-bar-ticks"),
        ],
        className="bl-bar",
        role="img",
        **{"aria-label": f"{valor:g} µg/m³ sobre la escala de condiciones"},
    )


def _bloque_pm(titulo: str, valor: float, contaminante: str, cond: str, es_det: bool):
    return html.Div(
        [
            html.Div(titulo, className="bl-pm-title"),
            html.Div([html.Span(f"{valor:g}", className="bl-pm-value"), html.Span("µg/m³ · prom. 24 h", className="bl-pm-unit")]),
            html.Div([html.Span(cond, className="bl-tag"), html.Span("Determina", className="bl-det") if es_det else None]),
            comp_barra(valor, contaminante),
        ],
        className=f"bl-pm-block {_c(cond)}",
    )


def _lista(items, evitar: bool = False):
    return html.Ul([html.Li(t) for t in items], className="bl-list is-avoid" if evitar else "bl-list")


def _aviso(texto: str, tipo: str = "warn", etiqueta: str = ""):
    return html.Div([html.B(etiqueta) if etiqueta else None, html.Span(texto)], className=f"bl-notice is-{tipo}", role="status")


def _card(titulo: str, *hijos):
    return html.Div([html.H3(titulo, className="bl-card-title"), *hijos], className="bl-card")


def comp_vigencia(est: Estado, hoy: date | None = None, ahora: datetime | None = None, modo: str = "tecnico") -> "html.Div":
    hoy, ahora = hoy or hoy_local(), ahora or datetime.now(timezone.utc)
    bloques = []
    if est.demo and modo != "usual":
        bloques.append(_aviso("Datos de demostración.", "demo", "Demo"))
    elif not est.demo:
        partes = []
        if est.fuente:
            partes.append(est.fuente)
        if est.actualizado:
            partes.append(est.actualizado.astimezone(TZ_LOCAL).strftime("%d/%m %H:%M") + TZ_ETQ)
        if partes and modo != "usual":
            bloques.append(html.Div(" · ".join(partes), className="bl-meta"))
        if est.actualizado and ahora - est.actualizado > timedelta(hours=MAX_ANTIGUEDAD_H):
            bloques.append(_aviso(f"Datos con más de {MAX_ANTIGUEDAD_H:g} h de antigüedad.", "warn", "Desactualizado"))
    if est.aviso:
        bloques.append(_aviso(est.aviso, "info", "Aviso"))
    return html.Div(bloques, className="bl-vigencia")


def comp_tarjetas_dias(est: Estado, idx: int, modo: str = "tecnico") -> "html.Div":
    if len(est.dias) < 2:
        return html.Div()
    usual = modo == "usual" and interp is not None
    tarjetas = []
    for i, (_, etq, p) in enumerate(est.dias):
        c = clasificar(p.pm10, p.pm25).condicion
        tarjetas.append(
            html.Button(
                [
                    html.Div(etq, className="bl-day-when"),
                    html.Div(interp.NOMBRES[c] if usual else c, className="bl-day-cond"),
                    html.Div(c if usual else f"MP2,5 {p.pm25:g} · MP10 {p.pm10:g}", className="bl-day-pm"),
                ],
                id={"type": "dia", "index": i},
                n_clicks=0,
                className=f"bl-day {_c(c)}",
                title=f"Ver {etq}",
                **{"aria-pressed": str(i == idx).lower()},
            )
        )
    return html.Div(tarjetas, className="bl-days")


def comp_escala(activa: str) -> "html.Ol":
    return html.Ol(
        [
            html.Li(
                html.Span(c),
                className=_c(c) + (" is-active" if c == activa else ""),
                title=c,
                **({"aria-current": "true"} if c == activa else {}),
            )
            for c in CONDICIONES
        ],
        className="bl-scale",
    )


def comp_hero(clas: Clasificacion, p: Pronostico, etiqueta: str, perfil: str) -> "html.Div":
    cond = clas.condicion
    u = next((x for x in UMBRALES if x.condicion == cond), None)
    icap = f"ICAP ≥ {u.icap}" if u else f"ICAP < {UMBRALES[-1].icap}"
    return html.Section(
        [
            html.Div([
                html.P(f"Calidad del aire prevista · {etiqueta}", className="bl-kicker"),
                html.H2(cond, className="bl-cond"),
                html.P(ACCIONES[cond][perfil][0], className="bl-lead"),
                comp_escala(cond),
                html.P(f"{icap} · Determina {clas.determinante}, el más desfavorable de los dos.", className="bl-basis"),
            ]),
            html.Div(
                [
                    _bloque_pm("MP2,5 (partículas finas)", p.pm25, "pm25", clas.cond_pm25, clas.determinante in ("PM2,5", "PM10 y PM2,5")),
                    _bloque_pm("MP10", p.pm10, "pm10", clas.cond_pm10, clas.determinante in ("PM10", "PM10 y PM2,5")),
                ],
                className="bl-pm",
            ),
        ],
        className=f"bl-hero {_c(cond)}",
    )


def comp_acciones(cond: str, perfil: str, fecha: date, modo: str = "tecnico") -> "html.Div":
    _, hacer, evitar = (interp.CONSEJOS if (modo == "usual" and interp is not None) else ACCIONES)[cond][perfil]
    cols = [html.Div([html.Div("Conviene", className="bl-subhead"), _lista(hacer)])]
    if evitar:
        cols.append(html.Div([html.Div("Evita", className="bl-subhead"), _lista(evitar, True)]))
    extra = []
    if perfil == "sensibles":
        extra.append(html.P(f"Incluye a: {GRUPOS_SENSIBLES}.", className="bl-note"))
    if not en_periodo_gec(fecha) and cond in ("Alerta", "Preemergencia", "Emergencia"):
        extra.append(_aviso("Fuera del período GEC (1 mayo – 31 agosto): medidas coercitivas sujetas a resolución.", "info", "Nota"))
    return _card(f"Para ti · {PERFILES[perfil].lower()}", html.Div(cols, className="bl-two"), *extra)


def _fact(etiqueta: str, valor: str, efecto: str = "", cond: str = ""):
    v = html.Span(valor, className=f"bl-tag {_c(cond)}") if cond else html.Div(valor, className="bl-fact-v")
    return html.Div([html.Dt(etiqueta), html.Dd([v, html.Div(efecto, className="bl-fact-e") if efecto else None])], className="bl-fact")


def comp_meteo(m: Meteo, modo: str = "tecnico") -> "html.Div":
    hechos = [
        _fact("Cielo", m.cielo),
        _fact("Temperatura", f"{m.t_min:.0f}° mín. / {m.t_max:.0f}° máx."),
        _fact("Viento", f"{m.viento_dir} · {m.viento_ms:.1f} m/s ({m.viento_ms * 3.6:.0f} km/h)", efecto_viento(m.viento_ms)),
        _fact("Ventilación", m.ventilacion, VENT_EFECTO[m.ventilacion], VENT_COND[m.ventilacion]),
    ]
    if m.prob_lluvia > 0:
        hechos.append(_fact("Lluvia", f"{m.prob_lluvia:.0f} %", "La lluvia ayuda a limpiar el aire." if m.prob_lluvia >= 50 else ""))
    if m.inversion:
        hechos.append(_fact("Inversión térmica", "Sí", "El aire frío queda atrapado bajo una capa más cálida: los contaminantes se acumulan."))
    return _card("El tiempo y qué significa", html.Dl(hechos, className="bl-facts"))


def comp_tabla_umbrales(activa: str) -> "html.Div":
    filas = [("Bueno", f"< {UMBRALES[-1].icap}", f"< {UMBRALES[-1].pm10:g}", f"< {UMBRALES[-1].pm25:g}")]
    filas += [(u.condicion, f"≥ {u.icap}", f"≥ {u.pm10:g}", f"≥ {u.pm25:g}") for u in reversed(UMBRALES)]
    rows = [
        html.Tr(
            [html.Td(html.Span(c, className="bl-tag")), html.Td(icap), html.Td(p10), html.Td(p25)],
            className=f"{_c(c)}" + (" is-active" if c == activa else ""),
            **({"aria-current": "true"} if c == activa else {}),
        )
        for c, icap, p10, p25 in filas
    ]
    cab = html.Tr([html.Th(t) for t in ("Condición", "ICAP", "MP10 · 24 h [µg/m³]", "MP2,5 · 24 h [µg/m³]")])
    return html.Div([
        html.Div(html.Table([html.Thead(cab), html.Tbody(rows)], className="bl-table"), className="bl-tablewrap"),
        html.P("Cada contaminante alcanza la condición cuyo umbral iguala o supera; la condición final es la más desfavorable.", className="bl-note"),
    ])


# =====================================================================================
# 5b. VISTA «EN LENGUAJE DIARIO» EDITORIAL Y ASIMÉTRICA (CON GALE E ÍCONO DE MASCARILLA)
# =====================================================================================
def comp_hero_usual(clas: Clasificacion, p: Pronostico, etiqueta: str, perfil: str) -> "html.Section":
    cond = clas.condicion
    deporte_v, deporte_e = interp.deporte(cond)
    vent_v, _ = interp.ventanas(cond)
    accion_principal = interp.consejo(cond, perfil)[0]
    tiempo_resumen = f"{p.meteo.cielo} · {p.meteo.t_min:.0f}° a {p.meteo.t_max:.0f}°C · Ventilación {p.meteo.ventilacion.lower()}"

    return html.Section(
        [
            html.Div([
                html.P(f"{etiqueta} · {tiempo_resumen}", className="bl-kicker"),
                html.H2(accion_principal, className="bl-cond", style={"fontSize": "clamp(1.35rem, 2.2vw, 1.75rem)"}),
                html.P(
                    f"Calidad del aire: {interp.NOMBRES[cond]} (nivel oficial {cond}).",
                    className="bl-lead",
                ),
            ]),
            html.Div(
                [
                    html.Div([
                        html.Div("Salir a entrenar", className="us-stat-label"),
                        html.Div(deporte_v, className="us-stat-val"),
                        html.Div(deporte_e, className="us-stat-sub"),
                    ]),
                    html.Div([
                        html.Div("Ventanas", className="us-stat-label"),
                        html.Div(vent_v, className="us-stat-val"),
                        html.Div(f"Nivel oficial: {cond}", className="us-stat-sub"),
                    ]),
                    html.Div([
                        html.Div("Carga estimada", className="us-stat-label"),
                        html.Div(interp.cig_corto(p.pm25), className="us-stat-val"),
                        html.Div(interp.equivalencia_trote(p.pm25), className="us-stat-sub"),
                    ]),
                ],
                className="us-hero-stats",
            ),
        ],
        className=f"bl-hero {_c(cond)}",
    )

def comp_zonas_actividad_usual(cond: str, p: Pronostico, comunas_limpias: list[str] | None = None) -> "html.Section":
    if comunas_limpias is None:
        from src.boletin.mapa_estaciones import resolver_estaciones
        estaciones = sorted(resolver_estaciones(p.pm10, p.pm25), key=lambda x: x["icap"])
        comunas_limpias = [e["comuna"] for e in estaciones[:3]]
    mejores = comunas_limpias
    comunas_txt = ", ".join(mejores) or "sin estaciones con datos"
    calor = p.meteo.t_max >= 28

    if cond in ("Bueno", "Regular"):
        trek_w = f"{comunas_txt} · Precordillera (San Carlos, Quebrada de Macul, Mahuida)"
        trek_t = "Sal antes de las 10:00 o tras las 18:00 por calor." if calor else "Senderos abiertos; aire más limpio sobre 900 m s. n. m."
        walk_w = f"{comunas_txt} · Parques urbanos (Bicentenario, Araucano, Quinta Normal)"
        walk_t = "Buena jornada para caminar tranquilo en áreas verdes."
        run_w = f"{comunas_txt} · Circuitos interiores sin tráfico"
        run_t = "Trote normal en parque." if cond == "Bueno" else "Ritmo suave lejos de avenidas."
    elif cond == "Alerta":
        trek_w = f"{mejores[0] if mejores else 'Zona alta'} (cota media) · Precordillera ventilada"
        trek_t = "Elige una ruta corta y sin pendiente fuerte."
        walk_w = f"{comunas_txt} · Plazas arboladas de barrio"
        walk_t = "Caminata breve fuera de horas punta."
        run_w = "Bajo techo o trote suave en sector oriente"
        run_t = "Evita esfuerzos intensos afuera."
    else:
        trek_w = "Posponer salida a cerros"
        trek_t = f"Nivel {cond}: mejor quédate en casa."
        walk_w = "Solo traslados breves necesarios"
        walk_t = "Evita pasar tiempo prolongado afuera."
        run_w = "Entrenamiento bajo techo"
        run_t = f"Nivel {cond}: hoy no trotes al aire libre."

    return html.Section(
        [
            html.Div(
                [
                    html.H3("Dónde conviene salir hoy", className="us-section-title"),
                    html.P(f"Comunas más limpias: {comunas_txt}", className="us-section-meta"),
                ],
                className="us-section-head",
            ),
            html.Div(
                [
                    html.Div(
                        [
                            html.Div("Trekking", className="us-activity-name"),
                            html.Div(trek_w, className="us-activity-where"),
                            html.P(trek_t, className="us-activity-why"),
                        ],
                        className="us-activity-col",
                    ),
                    html.Div(
                        [
                            html.Div("Caminar", className="us-activity-name"),
                            html.Div(walk_w, className="us-activity-where"),
                            html.P(walk_t, className="us-activity-why"),
                        ],
                        className="us-activity-col",
                    ),
                    html.Div(
                        [
                            html.Div("Trotar", className="us-activity-name"),
                            html.Div(run_w, className="us-activity-where"),
                            html.P(run_t, className="us-activity-why"),
                        ],
                        className="us-activity-col",
                    ),
                ],
                className="us-activity-list",
            ),
        ],
        className="us-section",
    )


def comp_accion_y_tiempo_usual(cond: str, perfil: str, p: Pronostico) -> "html.Section":
    _, hacer, evitar = interp.CONSEJOS[cond][perfil]
    m = p.meteo
    v_txt, _ = interp.viento(m.viento_ms)
    rows_tiempo = [
        ("Temperatura", f"{m.t_min:.0f}° mín. / {m.t_max:.0f}° máx."),
        ("Viento", f"{v_txt} ({m.viento_dir} · {m.viento_ms:.1f} m/s)"),
        ("Renovación", f"{m.ventilacion} · {interp.VENTILACION[m.ventilacion]}"),
    ]
    if m.prob_lluvia > 0:
        rows_tiempo.append(("Prob. lluvia", f"{m.prob_lluvia:.0f} %"))
    if m.inversion:
        rows_tiempo.append(("Inversión térmica", "Presente (acumula humo abajo)"))

    return html.Section(
        [
            html.Div(
                [
                    html.Div([
                        html.H3(f"Para ti · {PERFILES[perfil]}", className="us-section-title"),
                        html.Div([
                            html.Div("Conviene", className="bl-subhead", style={"marginTop": "10px"}),
                            _lista(hacer),
                            html.Div("Evita", className="bl-subhead") if evitar else None,
                            _lista(evitar, True) if evitar else None,
                        ]),
                    ]),
                    html.Div([
                        html.H3("Tiempo y ventilación", className="us-section-title"),
                        html.Div(
                            [
                                html.Div(
                                    [html.Span(k, className="us-metric-k"), html.Span(v, className="us-metric-v")],
                                    className="us-metric-row",
                                )
                                for k, v in rows_tiempo
                            ],
                            style={"marginTop": "8px"},
                        ),
                    ]),
                ],
                className="us-split",
            ),
        ],
        className="us-section",
    )


def comp_panel_autoridad(cond: str) -> "html.Div":
    return _card(f"Medidas de la autoridad · {cond}", _lista(MEDIDAS[cond]["autoridad"]))


def comp_panel_recomendaciones(cond: str) -> "html.Div":
    todas = []
    for grupo, items in MEDIDAS[cond]["personas"].items():
        todas += [html.Div(grupo, className="bl-subhead"), _lista(items)]
    return _card("Recomendaciones por grupo", *todas)


def comp_panel_umbrales(cond: str) -> "html.Div":
    return _card("¿Cómo se clasifica?", comp_tabla_umbrales(cond))


def comp_panel_fuentes() -> "html.Div":
    return _card("Fuentes y notas", html.P(NOTA_FUENTES, className="bl-note"))


def comp_error(mensaje: str) -> "html.Div":
    return html.Div(
        [
            html.Strong(mensaje),
            html.P("Intenta de nuevo en unos minutos. Oficial: sinca.mma.gob.cl y airerm.mma.gob.cl.", className="bl-note"),
        ],
        className="bl-notice is-error bl-error",
        role="alert",
    )


def construir_vista(
    estado: dict | None,
    dia,
    perfil: str | None,
    hoy: date | None = None,
    ahora: datetime | None = None,
    modo: str = "tecnico",
    incluir_mapa: bool = True,
    comunas_limpias: list[str] | None = None,
    mapa_personalizado=None,           # ← NUEVO
):
    hoy = hoy or hoy_local()
    vacio = html.Div()
    if estado is None:
        return vacio, vacio, html.Div("Cargando la calidad del aire…", className="bl-loading")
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
    usual = modo == "usual" and interp is not None
    from src.boletin.mapa_estaciones import comp_mapa_estaciones

    if usual:
        cuerpo = html.Div(
            className="bl-body is-usual us-editorial-grid",
            children=[
                html.Div(
                    className="us-col-main",
                    children=[
                        comp_hero_usual(clas, pron, etiqueta, perfil),
                        comp_zonas_actividad_usual(c, pron, comunas_limpias),
                        mapa_personalizado if mapa_personalizado is not None else (
                            html.Details(
                                [
                                    html.Summary("Mapa de estaciones por comuna"),
                                    mapa_personalizado if mapa_personalizado is not None else (
                                        html.Div(comp_mapa_estaciones(pron.pm10, pron.pm25), className="bl-embed")
                                        if incluir_mapa else None
                                    ),
                                ],
                                className="us-disclosure",
                            ) if incluir_mapa else None
                        ),
                    ],
                ),
                html.Div(
                    className="us-col-side",
                    children=[
                        comp_accion_y_tiempo_usual(c, perfil, pron),
                        html.Details(
                            [
                                html.Summary(f"Medidas oficiales GEC ({c}) y cifras técnicas"),
                                html.Div([
                                    html.P(
                                        f"MP2,5: {pron.pm25:g} µg/m³ · MP10: {pron.pm10:g} µg/m³ (prom. 24 h) · Determina: {clas.determinante}.",
                                        className="bl-note",
                                    ),
                                    _lista(MEDIDAS[c]["autoridad"]),
                                    html.P(
                                        f"{interp.NOTA_EQUIVALENCIA} {NOTA_FUENTES}",
                                        className="bl-note",
                                        style={"marginTop": "10px"},
                                    ),
                                ]),
                            ],
                            className="us-disclosure",
                        ),
                    ],
                ),
            ],
        )
    else:
        cols = [
            html.Div(
                [html.Div(comp_acciones(c, perfil, fecha), className="bl-cell o1"), html.Div(comp_panel_umbrales(c), className="bl-cell o5")],
                className="bl-col",
            ),
            html.Div(
                [html.Div(comp_meteo(pron.meteo), className="bl-cell o2"), html.Div(comp_panel_recomendaciones(c), className="bl-cell o4")],
                className="bl-col",
            ),
            html.Div(
                [html.Div(comp_panel_autoridad(c), className="bl-cell o3"), html.Div(comp_panel_fuentes(), className="bl-cell o6")],
                className="bl-col",
            ),
        ]
        cuerpo = html.Div(
            [
                comp_hero(clas, pron, etiqueta, perfil),
                html.Div(cols, className="bl-grid"),
                html.Div(comp_mapa_estaciones(pron.pm10, pron.pm25), className="bl-embed")
                if incluir_mapa else None,
            ],
            className="bl-body",
        )
    return comp_vigencia(est, hoy, ahora, modo), comp_tarjetas_dias(est, i, modo), cuerpo

# =====================================================================================
# 6. APLICACIÓN
# =====================================================================================
FONTS = (
    "https://fonts.googleapis.com/css2?family=Source+Sans+3:wght@400;500;600;700;800"
    "&family=Source+Serif+4:wght@500;600&display=swap"
)
COND_VARS = ":root{" + "".join(f"--c-{c.lower()}:{ESTILO[c][0]};--on-c-{c.lower()}:{ESTILO[c][1]};" for c in CONDICIONES) + "}"
ASSETS = str(ASSETS_DIR)


def build_layout(standalone: bool = False):
    extra, control, btn_tema_standalone = [], None, None
    if standalone:
        from src.ui import modo as _modo
        extra = [_modo.store(), _modo.flag(), dcc.Store(id="theme", storage_type="local", data="light")]
        control = _modo.control()
        btn_tema_standalone = html.Button("☾", id="btn-theme", n_clicks=0, className="theme-icon-btn", type="button")

    catalogo = cargar_catalogo()
    opciones_esc = [{"label": "Estado actual", "value": "__fuente__"}] + [
        {"label": v.get("nombre", k), "value": k}
        for k, v in catalogo.items()
        if isinstance(v, dict)
    ]

    return html.Div(
        [
            dcc.Store(id="estado"),
            dcc.Store(id="dia-sel", data=0),
            dcc.Interval(id="refresco", interval=REFRESCO_S * 1000),
            *extra,
            html.Header(
                [
                    html.Div([
                        html.P(id="hoy-kicker", children="Región Metropolitana · GEC 2026", className="bl-kicker"),
                        html.H1("Calidad del aire", className="bl-brand"),
                    ]),
                    html.Div(
                        [
                            html.Div([
                                html.Div("Escenario", className="bl-label"),
                                dcc.Dropdown(
                                    id="escenario-sel",
                                    options=opciones_esc,
                                    value="__fuente__",
                                    clearable=False,
                                    style={"minWidth": "195px"},
                                ),
                            ]),
                            html.Div([
                                html.Div("Perfil", className="bl-label"),
                                dcc.RadioItems(
                                    id="perfil",
                                    options=[{"label": v, "value": k} for k, v in PERFILES.items()],
                                    value="general",
                                    className="bl-seg",
                                    persistence=True,
                                    persistence_type="local",
                                ),
                            ]),
                            html.Div(id="hoy-mascot-wrap", children=comp_mascota_reactiva("Bueno")),
                            btn_tema_standalone,
                            control,
                        ],
                        className="us-header-controls",
                    ),
                ],
                className="bl-top",
            ),
            html.Div(id="vigencia"),
            html.Div(id="dias"),
            html.Main(html.Div("Cargando la calidad del aire…", className="bl-loading"), id="vista"),
        ],
        id="bl-root",
        className="bl is-usual",
        **{"data-theme": "light"},
    )


def registrar(app):
    from flask import jsonify, request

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
        if not TOKEN_ACTUALIZACION:
            return jsonify(error="La actualización externa está deshabilitada."), 403
        if not hmac.compare_digest(
            request.headers.get("Authorization", "").encode(),
            f"Bearer {TOKEN_ACTUALIZACION}".encode(),
        ):
            return jsonify(error="No autorizado."), 401
        if FUENTE_DATOS:
            return jsonify(error="La fuente se configura con FUENTE_DATOS; esta app no la sobrescribe."), 409
        return None

    app.clientside_callback(
        """
        function(currentTheme) {
            const t = (currentTheme === 'dark' || currentTheme === 'light') ? currentTheme : 'light';
            document.documentElement.setAttribute('data-theme', t);
            return t;
        }
        """,
        Output("bl-root", "data-theme"),
        Input("theme", "data"),
    )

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
        return jsonify({
            k: {"nombre": v.get("nombre", k), "descripcion": v.get("descripcion", ""), "dias": len(v.get("dias", []))}
            for k, v in cat.items()
            if isinstance(v, dict)
        })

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

    @app.callback(
        Output("estado", "data"),
        Input("refresco", "n_intervals"),
        Input("escenario-sel", "value"),
    )
    def _cargar(_, escenario_sel):
        if escenario_sel and escenario_sel != "__fuente__":
            try:
                return estado_de_escenario(escenario_sel)
            except (KeyError, OSError, ValueError) as e:
                return {"error": f"No se pudo cargar el escenario '{escenario_sel}': {e}"}
        try:
            return estado_a_json(obtener_estado())
        except EstadoNoDisponible as e:
            return {"error": str(e)}

    @app.callback(
        Output("dia-sel", "data"),
        Input({"type": "dia", "index": ALL}, "n_clicks"),
        Input("escenario-sel", "value"),
        prevent_initial_call=True,
    )
    def _elegir_dia(clicks, _escenario_sel):
        if ctx.triggered_id == "escenario-sel":
            return 0
        t = ctx.triggered_id
        if not any(clicks or []) or not isinstance(t, dict):
            raise PreventUpdate
        return t["index"]

    @app.callback(
        Output("vigencia", "children"),
        Output("dias", "children"),
        Output("vista", "children"),
        Output("bl-root", "className"),
        Output("hoy-mascot-wrap", "children"),
        Input("estado", "data"),
        Input("dia-sel", "data"),
        Input("perfil", "value"),
        Input("modo", "data"),
    )
    def _vista(estado, dia, perfil, modo):
        modo_activo = modo if modo in ("usual", "tecnico") else "usual"
        vig, dias_ui, cuerpo = construir_vista(estado, dia, perfil, modo=modo_activo)
        clase_raiz = "bl is-usual" if modo_activo == "usual" else "bl"
        mascot = comp_mascota_reactiva("Bueno")
        if isinstance(estado, dict) and "dias" in estado:
            try:
                est = parse_estado(estado, hoy_local())
                i = min(max(int(dia or 0), 0), len(est.dias) - 1)
                _, _, pron = est.dias[i]
                cond = clasificar(pron.pm10, pron.pm25).condicion
                mascot = comp_mascota_reactiva(
                    condicion=cond,
                    prob_lluvia=pron.meteo.prob_lluvia,
                    humedad=pron.meteo.humedad,
                    viento_ms=pron.meteo.viento_ms,
                )
            except Exception:
                pass
        return vig, dias_ui, cuerpo, clase_raiz, mascot

    return app


def crear_app():
    if Dash is None:
        raise SystemExit("Falta Dash. Instálalo con:  pip install -r requirements.txt")
    for css in ("base.css", "boletin.css"):
        if not any(os.path.exists(os.path.join(ASSETS, sub, css)) for sub in ("", "css")):
            log.warning("Falta assets/%s: la interfaz se verá sin estilos.", css)
    app = Dash(
        __name__,
        title="Calidad del aire · Región Metropolitana",
        assets_folder=ASSETS,
        external_stylesheets=[FONTS],
        meta_tags=[{"name": "viewport", "content": "width=device-width, initial-scale=1"}],
    )
    app.index_string = (
        '<!DOCTYPE html><html lang="es"><head>{%metas%}<title>{%title%}</title>{%favicon%}{%css%}'
        f"<style>{COND_VARS}</style></head><body>{{%app_entry%}}<footer>{{%config%}}{{%scripts%}}{{%renderer%}}</footer></body></html>"
    )
    app.layout = build_layout(standalone=True)
    from src.ui import modo as _modo
    _modo.registrar(app)
    app.clientside_callback(
        """
        function(nClicks, currentTheme) {
            if (!nClicks) return window.dash_clientside.no_update;
            const next = currentTheme === 'dark' ? 'light' : 'dark';
            return next;
        }
        """,
        Output("theme", "data", allow_duplicate=True),
        Input("btn-theme", "n_clicks"),
        State("theme", "data"),
        prevent_initial_call=True,
    )
    return registrar(app)


_APP = None


def _app():
    global _APP
    if _APP is None:
        _APP = crear_app()
    return _APP


def __getattr__(nombre):
    if nombre == "app":
        return _app()
    if nombre == "server":
        return _app().server
    raise AttributeError(nombre)


def main():
    host = os.environ.get("TC_HOST") or os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("TC_PORT") or os.environ.get("PORT", "8050"))
    _app().run(host=host, port=port, debug=os.environ.get("TC_DEBUG", "0") == "1")


if __name__ == "__main__":
    main()
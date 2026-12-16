"""Dosis inhalada referencial, no clínica: concentración × ventilación × duración, atenuada por la altitud."""
from __future__ import annotations

from dataclasses import dataclass

from src.dominio.interpretacion import CIG_PM25_DIA

COTA_VALLE_M = 550.0
VOLUMEN_DIA_M3 = 14.4

PERFILES_ACTIVIDAD = {
    "Caminata": {
        "ve_l_min": 22.0,
        "duracion_defecto_min": 45,
        "cota_defecto_m": 580,
        "descripcion": "Paso urbano o parque (VE ≈ 22 L/min)",
    },
    "Trekking": {
        "ve_l_min": 35.0,
        "duracion_defecto_min": 120,
        "cota_defecto_m": 1150,
        "descripcion": "Ascenso en sendero/cerro (VE ≈ 35 L/min)",
    },
    "Trote": {
        "ve_l_min": 50.0,
        "duracion_defecto_min": 40,
        "cota_defecto_m": 600,
        "descripcion": "Carrera aeróbica continua (VE ≈ 50 L/min)",
    },
}

COTAS_REFERENCIA = (
    ("la campana", 1500),
    ("pochoco", 1450),
    ("provincia", 1600),
    ("manquehue", 1350),
    ("san ramón", 1550),
    ("ramon", 1550),
    ("quebrada de macul", 1100),
    ("mahuida", 1050),
    ("san carlos", 1050),
    ("farellones", 2300),
    ("cajón del maipo", 1200),
    ("cajon del maipo", 1200),
    ("san cristóbal", 820),
    ("san cristobal", 820),
    ("santa lucía", 620),
    ("santa lucia", 620),
    ("lo barnechea", 950),
    ("las condes", 780),
    ("la reina", 740),
    ("peñalolén", 720),
    ("penalolen", 720),
    ("vitacura", 700),
    ("puente alto", 680),
    ("providencia", 610),
    ("ñuñoa", 590),
    ("nunoa", 590),
    ("santiago", 560),
    ("maipú", 500),
    ("maipu", 500),
    ("pudahuel", 480),
)


@dataclass(frozen=True)
class ResultadoExposicion:
    actividad: str
    duracion_min: float
    duracion_es_defecto: bool
    distancia_km: float | None
    altitud_m: float
    altitud_es_defecto: bool
    ve_l_min: float
    volumen_aire_m3: float
    factor_altura: float
    pureza_relativa_pct: int
    pm25_base: float
    pm10_base: float
    pm25_efectivo: float
    pm10_efectivo: float
    pm25_inhalado_ug: float
    pm10_inhalado_ug: float
    equiv_cigarrillos_actividad: float
    explicacion_altura: str


def inferir_altitud_lugar(comuna_lugar: str, actividad: str) -> tuple[float, bool]:
    texto = (comuna_lugar or "").strip().lower()
    for clave, cota in COTAS_REFERENCIA:
        if clave in texto:
            return float(cota), True
    perfil = PERFILES_ACTIVIDAD.get(actividad) or PERFILES_ACTIVIDAD["Caminata"]
    return float(perfil["cota_defecto_m"]), True


def calcular_factor_altura(altitud_m: float, condicion: str) -> tuple[float, int, str]:
    cota = max(0.0, min(float(altitud_m), 5500.0))
    if cota <= 650.0:
        return (
            1.0,
            100,
            f"Cota de valle ({cota:.0f} m s. n. m.): se aplica el 100 % de la concentración superficial prevista.",
        )

    desnivel = cota - COTA_VALLE_M
    episodio = condicion in ("Alerta", "Preemergencia", "Emergencia")
    piso = 0.65 if episodio else 0.45
    reduccion = min(1.0 - piso, (desnivel / 100.0) * 0.045)
    factor = round(max(piso, 1.0 - reduccion), 3)
    pureza_pct = int(round((1.0 - factor) * 100))

    if episodio:
        nota = (
            f"Cota {cota:.0f} m s. n. m. (+{desnivel:.0f} m sobre valle): reducción estimada de ~{pureza_pct} % "
            f"(factor {factor:.2f}×). Al haber {condicion}, la columna contaminada sube y se mantiene un piso mínimo de {int(piso * 100)} %."
        )
    else:
        nota = (
            f"Cota {cota:.0f} m s. n. m. (+{desnivel:.0f} m sobre valle): aire ~{pureza_pct} % menos cargado "
            f"que el valle (factor {factor:.2f}×) por menor influencia de emisiones urbanas bajas."
        )
    return factor, pureza_pct, nota


def estimar_exposicion(
    actividad: str,
    pm25_base: float,
    pm10_base: float,
    condicion: str = "Regular",
    duracion_min: float | None = None,
    distancia_km: float | None = None,
    altitud_m: float | None = None,
    comuna_lugar: str = "",
) -> ResultadoExposicion:
    act = actividad if actividad in PERFILES_ACTIVIDAD else "Caminata"
    perfil = PERFILES_ACTIVIDAD[act]
    ve_l_min = float(perfil["ve_l_min"])

    dur_defecto = False
    if duracion_min is not None and duracion_min > 0:
        dur = float(duracion_min)
    elif distancia_km is not None and distancia_km > 0:
        ritmo_min_km = {"Trote": 6.0, "Caminata": 12.0, "Trekking": 18.0}[act]
        dur = round(float(distancia_km) * ritmo_min_km, 1)
        dur_defecto = True
    else:
        dur = float(perfil["duracion_defecto_min"])
        dur_defecto = True

    if altitud_m is not None and altitud_m > 0:
        cota = float(altitud_m)
        alt_defecto = False
    else:
        cota, alt_defecto = inferir_altitud_lugar(comuna_lugar, act)

    factor_alt, pureza_pct, exp_alt = calcular_factor_altura(cota, condicion)

    pm25_ef = round(max(0.0, float(pm25_base)) * factor_alt, 1)
    pm10_ef = round(max(0.0, float(pm10_base)) * factor_alt, 1)

    vol_m3 = round((ve_l_min / 1000.0) * dur, 2)
    pm25_ug = round(pm25_ef * vol_m3, 1)
    pm10_ug = round(pm10_ef * vol_m3, 1)

    equiv_cig = round(pm25_ug / (CIG_PM25_DIA * VOLUMEN_DIA_M3), 2)

    return ResultadoExposicion(
        actividad=act,
        duracion_min=dur,
        duracion_es_defecto=dur_defecto,
        distancia_km=float(distancia_km) if (distancia_km is not None and distancia_km > 0) else None,
        altitud_m=cota,
        altitud_es_defecto=alt_defecto,
        ve_l_min=ve_l_min,
        volumen_aire_m3=vol_m3,
        factor_altura=factor_alt,
        pureza_relativa_pct=pureza_pct,
        pm25_base=float(pm25_base),
        pm10_base=float(pm10_base),
        pm25_efectivo=pm25_ef,
        pm10_efectivo=pm10_ef,
        pm25_inhalado_ug=pm25_ug,
        pm10_inhalado_ug=pm10_ug,
        equiv_cigarrillos_actividad=equiv_cig,
        explicacion_altura=exp_alt,
    )

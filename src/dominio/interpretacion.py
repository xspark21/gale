"""Nombres de las condiciones GEC en lenguaje diario, consejos y equivalencia en cigarrillos."""
from __future__ import annotations

CIG_PM25_DIA = 22.0
NOTA_EQUIVALENCIA = (
    "Según Berkeley Earth (2015), respirar durante un día aire con 22 µg/m³ de MP2,5 equivale en riesgo de muerte "
    "prematura a fumar un cigarrillo; la cifra sale de comparar las muertes atribuidas a la contaminación en China "
    "con las atribuidas al tabaco en Estados Unidos."
)

NOMBRES = {
    "Bueno": "Aire limpio",
    "Regular": "Aire cargado",
    "Alerta": "Aire malo",
    "Preemergencia": "Aire muy malo",
    "Emergencia": "Aire peligroso",
}

DEPORTE = {
    "Bueno": ("Sí", "Puedes trotar o hacer deporte al aire libre sin restricciones."),
    "Regular": ("Con cuidado", "Puedes trotar, pero baja el ritmo y evita las calles con mucho tráfico. Si tienes asma o alergias, elige algo suave."),
    "Alerta": ("Mejor suave", "Prefiere caminar o hacer ejercicio dentro de casa. Si sales a trotar, que sea corto y tranquilo."),
    "Preemergencia": ("Mejor no", "Deja el trote para otro día: al correr respiras mucho más aire y también más contaminación. Haz ejercicio bajo techo."),
    "Emergencia": ("No salgas a entrenar", "Evita todo ejercicio al aire libre. Quédate dentro y haz solo actividad suave bajo techo."),
}
VENTANAS = {
    "Bueno": ("Ventila", "Abre las ventanas unos minutos para renovar el aire de tu casa."),
    "Regular": ("Ventila poco", "Abre unos minutos y cierra si notas olor a humo."),
    "Alerta": ("Ventila lo justo", "Abre solo unos minutos. Si afuera huele a humo, mantén cerrado."),
    "Preemergencia": ("Mantén cerrado", "Cierra ventanas y puertas, y no uses leña ni pellet para calefaccionar."),
    "Emergencia": ("Mantén cerrado", "Todo cerrado, y sin leña ni pellet. Sal solo por algo urgente."),
}
MASCARILLA = {
    "Bueno": ("No hace falta", "Con aire limpio no necesitas mascarilla."),
    "Regular": ("Opcional", "Si eres sensible (asma, alergias), puedes usarla en trayectos largos."),
    "Alerta": ("Si vas a estar afuera", "Usa una mascarilla N95 o FFP2 bien ajustada: las de tela o quirúrgicas frenan poco las partículas finas."),
    "Preemergencia": ("Úsala si sales", "Mascarilla N95 o FFP2 bien ajustada para las salidas necesarias."),
    "Emergencia": ("Úsala siempre afuera", "N95 o FFP2 bien ajustada, y reduce las salidas al mínimo."),
}

CONSEJOS = {
    "Bueno": ("Buen día para hacer lo de siempre.", ["Sal a caminar o a la plaza", "Ventila tu casa"], []),
    "Regular": ("Aire algo cargado, pero puedes seguir con tu día.", ["Haz tus actividades normales", "Ventila unos minutos"], ["Ejercicio muy intenso junto a calles con mucho tráfico"]),
    "Alerta": ("Aire malo: pasa menos tiempo afuera.", ["Haz solo las salidas necesarias, y cortas", "Ventila solo unos minutos"], ["Ejercicio fuerte afuera", "Usar leña o pellet para calefaccionar"]),
    "Preemergencia": ("Aire muy malo: sal solo si es necesario.", ["Mantén las ventanas cerradas", "Usa mascarilla N95 si debes salir"], ["Hacer ejercicio afuera", "Usar leña o pellet"]),
    "Emergencia": ("Aire peligroso: quédate dentro.", ["Mantén todo cerrado", "Sal solo por algo urgente y con mascarilla N95"], ["Hacer ejercicio afuera", "Usar leña o pellet"]),
}


def cigarrillos_dia(pm25: float) -> float:
    return max(pm25, 0.0) / CIG_PM25_DIA


def cigarrillos_texto(n: float) -> str:
    if n < 0.15:
        return "una fracción mínima de un cigarrillo"
    if n < 0.35:
        return "menos de un cuarto de cigarrillo"
    if n < 0.75:
        return "medio cigarrillo"
    m = round(n) if n >= 8 else round(n * 2) / 2
    if m == 1:
        return "1 cigarrillo"
    if m == 1.5:
        return "1 cigarrillo y medio"
    return f"{m:g}".replace(".", ",") + " cigarrillos"


def cig_corto(pm25: float) -> str:
    cigs = cigarrillos_dia(pm25)
    if cigs < 0.45:
        return "< ½ cigarrillo al día"
    return f"≈ {cigarrillos_texto(cigs)} al día"


def consejo(cond: str):
    return CONSEJOS[cond]


def consejos_del_tiempo(tmax: float, tmin: float, prob_lluvia: float, lluvia_mm: float, viento_kmh: float,
                        o3: float | None, guia_o3: float) -> list[str]:
    out = []
    if tmax >= 30:
        out.append(f"Calor: hasta {tmax:.0f} °C. Evita el sol directo entre 12:00 y 17:00 y toma agua seguido.")
    elif tmax >= 26:
        out.append(f"Día cálido ({tmax:.0f} °C): si haces deporte, mejor temprano o al atardecer.")
    if tmin <= 3:
        out.append(f"Mañana helada ({tmin:.0f} °C): abrígate y ojo con el hielo en calles y veredas.")
    elif tmin <= 8:
        out.append(f"Mañana fría ({tmin:.0f} °C): sal abrigado.")
    if prob_lluvia >= 60 or lluvia_mm >= 2:
        out.append(f"Lluvia probable ({prob_lluvia:.0f} %, {lluvia_mm:.1f} mm): lleva paraguas.")
    elif prob_lluvia >= 30:
        out.append(f"Podría llover ({prob_lluvia:.0f} %).")
    if viento_kmh >= 40:
        out.append(f"Viento fuerte (hasta {viento_kmh:.0f} km/h): cuidado con ramas y objetos sueltos.")
    if o3 is not None and o3 >= guia_o3 * 0.8:
        out.append("Ozono alto: sube por la tarde con el sol. Si vas a hacer ejercicio intenso, mejor antes de las 12:00.")
    return out

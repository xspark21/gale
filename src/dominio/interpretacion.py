"""Las equivalencias con cigarrillos son orientativas, no una medida médica."""
from __future__ import annotations

CIG_PM25_DIA = 38.0
FACTOR_TROTE = 3.2

NOTA_EQUIVALENCIA = (
    "Las equivalencias con cigarrillos son orientativas: comparan la masa de partículas finas (MP2,5) "
    "respiradas en una jornada habitual (combinando tiempo bajo techo y al aire libre, usando ~38 µg/m³ "
    "en 24 h como referencia por cigarrillo) y asumen ~3,2 veces más ventilación al trotar. "
    "No equivalen químicamente al humo de tabaco ni miden el efecto médico real."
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


def consejo(cond: str):
    return CONSEJOS[cond]


def cigarrillos_dia(pm25: float) -> float:
    return max(pm25, 0.0) / CIG_PM25_DIA


def cigarrillos_trote(pm25: float, horas: float = 1.0) -> float:
    return cigarrillos_dia(pm25) * horas * FACTOR_TROTE / 24.0


def _cig(n: float) -> str:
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


def equivalencia_dia(pm25: float) -> str:
    cigs = cigarrillos_dia(pm25)
    if cigs < 0.45:
        return "Carga de partículas muy baja durante el día (menos de medio cigarrillo en masa de MP2,5)."
    return f"Respirar este aire durante el día equivale en partículas finas a {_cig(cigs)}."


def equivalencia_trote(pm25: float, horas: float = 1.0) -> str:
    cigs = cigarrillos_trote(pm25, horas)
    if cigs < 0.15:
        return (
            "Una hora de trote hoy aporta una carga muy baja de partículas "
            "(una fracción menor de 1 cigarrillo en masa de MP2,5)."
        )
    return (
        f"Una hora de trote respirando este aire equivale en partículas finas a {_cig(cigs)} "
        f"(al correr respiras unas {FACTOR_TROTE:g} veces más aire que en reposo)."
    )


def cig_corto(pm25: float) -> str:
    cigs = cigarrillos_dia(pm25)
    if cigs < 0.45:
        return "< ½ cigarrillo/día"
    return f"≈ {_cig(cigs)}/día"


def resumen_estacion(cond: str, pm25: float):
    dep, ven, mas = DEPORTE[cond], VENTANAS[cond], MASCARILLA[cond]
    return [
        ("Aire hoy", NOMBRES[cond], f"Nivel oficial: {cond}"),
        ("Jornada habitual", cig_corto(pm25), "Comparación orientativa en masa de MP2,5."),
        ("Trote de 1 hora", "≈ " + _cig(cigarrillos_trote(pm25)), "Al correr respiras más aire."),
        ("Salir a trotar", dep[0], dep[1]),
        ("Ventanas", ven[0], ven[1]),
        ("Mascarilla", mas[0], mas[1]),
    ]

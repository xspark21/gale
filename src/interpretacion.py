"""Traducción de la condición GEC y de las concentraciones a lenguaje cotidiano («Usuario usual»).

Módulo puro (sin Dash): solo textos y cálculos. Los umbrales y la clasificación siguen viniendo de src/gec.py.

Las equivalencias con cigarrillos son ORIENTATIVAS:
- 38 µg/m³ de MP2,5 (promedio de 24 h) ≈ 1 cigarrillo al día: ajuste realista que considera ~15 mg de MP2,5
  por cigarrillo y una jornada mixta combinando tiempo bajo techo y al aire libre.
- Al trotar se respira más aire que en reposo; se usa un factor moderado de 3,2 (trote recreativo).
No son una medida médica ni el efecto real sobre la salud de una persona."""
from __future__ import annotations

CIG_PM25_DIA = 38.0   # µg/m³ de MP2,5 en 24 h que equivalen a 1 cigarrillo al día (exposición realista mixta)
FACTOR_TROTE = 3.2    # veces más aire respirado al trotar a ritmo moderado que en reposo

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
    "Bueno": ("Sí, adelante", "Es un buen día para salir a trotar o hacer deporte al aire libre."),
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

# CONSEJOS[condición][perfil] = (frase directa, qué conviene, qué evitar)
CONSEJOS = {
    "Bueno": {
        "general": ("Buen día para hacer lo de siempre.", ["Sal a caminar o a la plaza", "Ventila tu casa"], []),
        "sensibles": ("Puedes salir con tranquilidad.", ["Aprovecha para pasear al aire libre", "Ventila tu casa"], []),
        "deporte": ("Buen día para entrenar afuera.", ["Trota, anda en bici o juega al aire libre", "Hidrátate como siempre"], []),
    },
    "Regular": {
        "general": ("Aire algo cargado, pero puedes seguir con tu día.", ["Haz tus actividades normales", "Ventila unos minutos"],
                    ["Ejercicio muy intenso junto a calles con mucho tráfico"]),
        "sensibles": ("Si eres sensible, toma precauciones.", ["Lleva tus medicamentos si los usas", "Prefiere paseos cortos y tranquilos"],
                      ["Esfuerzos intensos al aire libre"]),
        "deporte": ("Entrena, pero con moderación.", ["Baja el ritmo y acorta la sesión", "Elige parques lejos de las avenidas"],
                    ["Series intensas junto al tráfico"]),
    },
    "Alerta": {
        "general": ("Aire malo: pasa menos tiempo afuera.", ["Haz solo las salidas necesarias, y cortas", "Ventila solo unos minutos"],
                    ["Ejercicio fuerte afuera", "Usar leña o pellet para calefaccionar"]),
        "sensibles": ("Niños, personas mayores y quienes tienen problemas respiratorios o del corazón: quédense dentro lo más posible.",
                      ["Quédate en casa si puedes", "Ten a mano tus medicamentos"], ["Salir sin necesidad", "Juegos o deporte afuera"]),
        "deporte": ("Hoy, mejor ejercicio bajo techo.", ["Cambia el trote por una rutina en casa o en el gimnasio", "Si sales, que sea corto y suave"],
                    ["Entrenamientos largos o intensos afuera"]),
    },
    "Preemergencia": {
        "general": ("Aire muy malo: sal solo si es necesario.", ["Mantén las ventanas cerradas", "Usa mascarilla N95 si debes salir"],
                    ["Hacer ejercicio afuera", "Usar leña o pellet"]),
        "sensibles": ("Quédate en casa con todo cerrado.", ["Evita salir y pide ayuda para trámites", "Consulta si te cuesta respirar"],
                      ["Cualquier esfuerzo al aire libre"]),
        "deporte": ("Hoy no se entrena afuera.", ["Haz actividad suave dentro de casa", "Retoma el trote cuando mejore el aire"],
                    ["Salir a correr o andar en bici"]),
    },
    "Emergencia": {
        "general": ("Aire peligroso: quédate dentro.", ["Mantén todo cerrado", "Sal solo por algo urgente y con mascarilla N95"],
                    ["Hacer ejercicio afuera", "Usar leña o pellet"]),
        "sensibles": ("Quédate dentro y mantén contacto con tu familia.",
                      ["Ten a mano tus medicamentos", "Llama a Salud Responde (600 360 7777) si te falta el aire"], ["Salir de casa"]),
        "deporte": ("No hagas ejercicio afuera.", ["Haz estiramientos o actividad muy suave dentro", "Espera a que mejore el aire"],
                    ["Cualquier entrenamiento al aire libre"]),
    },
}


def consejo(cond: str, perfil: str = "general"):
    return CONSEJOS[cond].get(perfil) or CONSEJOS[cond]["general"]


def deporte(cond: str):
    return DEPORTE[cond]


def ventanas(cond: str):
    return VENTANAS[cond]


def mascarilla(cond: str):
    return MASCARILLA[cond]


# ---- cigarrillos (orientativo y moderado) ----
def cigarrillos_dia(pm25: float) -> float:
    return max(pm25, 0.0) / CIG_PM25_DIA


def cigarrillos_trote(pm25: float, horas: float = 1.0) -> float:
    """Fracción de cigarrillo equivalente en partículas inhaladas durante `horas` de trote moderado."""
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
            f"Una hora de trote hoy aporta una carga muy baja de partículas "
            f"(una fracción menor de 1 cigarrillo en masa de MP2,5)."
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


# ---- tiempo atmosférico ----
def sensacion_termica(t_min: float, t_max: float) -> str:
    if t_max >= 30:
        return "Día caluroso"
    if t_max >= 24:
        return "Día cálido"
    if t_max >= 15:
        return "Día templado"
    if t_max >= 8:
        return "Día frío"
    return "Día muy frío"


def viento(v_ms: float):
    """(descripción, efecto sobre el aire) según el viento en m/s."""
    if v_ms < 1.5:
        return "Viento muy suave", "Casi no se mueve el aire: el humo y el polvo se quedan cerca del suelo."
    if v_ms < 3.5:
        return "Viento moderado", "Ayuda a despejar el aire solo en parte."
    return "Viento fuerte", "Ayuda a despejar el aire."


VENTILACION = {
    "Buena": "El aire se renueva bien.",
    "Regular": "El aire se renueva a medias.",
    "Mala": "El aire casi no se renueva: la contaminación se acumula.",
}
INVERSION = "Una capa de aire cálido encierra el aire frío cerca del suelo y atrapa el humo (inversión térmica)."


def lluvia(prob: float) -> str:
    return "Es probable que llueva: la lluvia ayuda a limpiar el aire." if prob >= 50 else "Poca probabilidad de lluvia."


def resumen_estacion(cond: str, pm25: float):
    """Filas (etiqueta, valor, detalle) para la ficha de una estación en lenguaje cotidiano."""
    dep, ven, mas = DEPORTE[cond], VENTANAS[cond], MASCARILLA[cond]
    return [
        ("Aire hoy", NOMBRES[cond], f"Nivel oficial: {cond}"),
        ("Jornada habitual", cig_corto(pm25), "Comparación orientativa en masa de MP2,5."),
        ("Trote de 1 hora", "≈ " + _cig(cigarrillos_trote(pm25)), "Al correr respiras más aire."),
        ("Salir a trotar", dep[0], dep[1]),
        ("Ventanas", ven[0], ven[1]),
        ("Mascarilla", mas[0], mas[1]),
    ]
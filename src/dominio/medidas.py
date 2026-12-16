"""Medidas y recomendaciones del Plan Operacional GEC 2026 (Región Metropolitana)."""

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


ACCIONES = {
    "Bueno": ("Buen día para tus actividades habituales.", ["Ventila tu vivienda", "Haz tus actividades al aire libre"], []),
    "Regular": ("Aire regular: sin episodio crítico, pero evita el ejercicio intenso cerca del tráfico.", ["Revisa el pronóstico antes de actividades largas al aire libre"], ["Ejercicio intenso en zonas de mucho tráfico"]),
    "Alerta": ("Alerta: baja la intensidad al aire libre y no uses leña.", ["Cierra puertas y ventanas en las horas de mayor contaminación", "Prefiere el transporte público"], ["Actividad física intensa al aire libre", "Calefactores a leña y quemas (prohibidos; el pellet está exceptuado)"]),
    "Preemergencia": ("Preemergencia: reduce el tiempo afuera y no uses leña ni pellet.", ["Cierra puertas y ventanas; usa purificador con filtro HEPA si tienes", "Calefacciona con electricidad u otra fuente que no queme madera", "Respeta la restricción vehicular o usa transporte público"], ["Actividad física al aire libre", "Leña y pellet"]),
    "Emergencia": ("Emergencia: quédate en el interior y evita el esfuerzo innecesario.", ["Mantén puertas y ventanas cerradas; usa purificador HEPA si tienes", "Usa transporte público o no te desplaces si no es indispensable"], ["Esfuerzo físico que no sea necesario", "Leña y pellet"]),
}

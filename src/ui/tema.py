"""Colores de Plotly, de las condiciones y de los campos del mapa. Deben coincidir con la paleta de assets/css/00-tokens.css."""
from __future__ import annotations

from bisect import bisect_right

FUENTE = "-apple-system, BlinkMacSystemFont, 'SF Pro Text', Inter, system-ui, sans-serif"

PALETAS = {
    "light": {"bg": "#ffffff", "fg": "#1c1c1e", "muted": "#636366", "line": "rgba(60,60,67,.12)",
              "accent": "#0062cc", "borde_comuna": "rgba(60,60,67,.5)", "mapa": "carto-positron",
              "medido": 0.5, "estimado": 0.2},
    "dark": {"bg": "#1c1c1e", "fg": "#f2f2f7", "muted": "#a1a1a6", "line": "rgba(120,120,128,.24)",
             "accent": "#5aaaff", "borde_comuna": "rgba(255,255,255,.42)", "mapa": "carto-darkmatter",
             "medido": 0.5, "estimado": 0.2},
}

ESTILOS = {"verde": "Con verde", "azul": "Azul y rojo", "daltonismo": "Daltonismo"}

_CONDICION = {
    "light": {"Bueno": "#248a3d", "Regular": "#b28600", "Alerta": "#d9690a",
              "Preemergencia": "#d70015", "Emergencia": "#8944ab", "Peligroso": "#7e0023"},
    "dark": {"Bueno": "#30d158", "Regular": "#ffd60a", "Alerta": "#ff9f0a",
             "Preemergencia": "#ff453a", "Emergencia": "#bf5af2", "Peligroso": "#c2185b"},
}
_CONDICION_DALTONISMO = {
    "light": {"Bueno": "#0b4fa8", "Regular": "#3a88d6", "Alerta": "#bf7e00",
              "Preemergencia": "#954a00", "Emergencia": "#5a2500", "Peligroso": "#230d00"},
    "dark": {"Bueno": "#2f78cf", "Regular": "#8ec6ff", "Alerta": "#9a5f0c",
             "Preemergencia": "#d98a20", "Emergencia": "#ffbf5c", "Peligroso": "#fff1d6"},
}
# «Peligroso» solo existe en la escala de la EPA, que tiene seis niveles
CLAVES_EPA = tuple(_CONDICION["light"])
SIN_DATO = "#8e8e93"

# el MP2,5 cambia de lado en 15 µg/m³, la guía de la OMS, y termina en 170, donde empieza Emergencia
CAMPOS = {
    "temp": {
        "light": {
            "verde": ((0, "#3463c9"), (9, "#4fb0cf"), (18, "#7cc48f"), (24, "#eed766"), (30, "#ee9748"), (35, "#d8433f"), (40, "#8f1743")),
            "azul": ((0, "#15489b"), (9, "#7faee6"), (18, "#eeedea"), (26, "#f0a59c"), (33, "#d53a3f"), (40, "#7d0f1e")),
            "daltonismo": ((0, "#0b4fa8"), (9, "#7fb0e0"), (18, "#eeeeec"), (26, "#f4ba70"), (33, "#d67812"), (40, "#7a3c00")),
        },
        "dark": {
            "verde": ((0, "#5b8def"), (9, "#3aa3c4"), (18, "#46a873"), (24, "#cdbb4f"), (30, "#e07f38"), (35, "#d43d3d"), (40, "#a81c4d")),
            "azul": ((0, "#6db3ff"), (9, "#2a62b0"), (18, "#4b4b4f"), (26, "#9c3238"), (33, "#e5484d"), (40, "#ffb9b0")),
            "daltonismo": ((0, "#7cc0ff"), (9, "#2d6cae"), (18, "#4b4b4f"), (26, "#96681d"), (33, "#efa63a"), (40, "#ffe6b0")),
        },
    },
    "pm25": {
        "light": {
            "verde": ((0, "#14713f"), (8, "#6cc088"), (15, "#eee07a"), (25, "#ee9748"), (35, "#d8433f"), (50, "#b02a42"), (170, "#450a3a")),
            "azul": ((0, "#15489b"), (8, "#7faee6"), (15, "#eeedea"), (25, "#f0a59c"), (35, "#dd5a58"), (50, "#b32630"), (170, "#47050f")),
            "daltonismo": ((0, "#0b4fa8"), (8, "#7fb0e0"), (15, "#eeeeec"), (25, "#f4ba70"), (35, "#dd8a2c"), (50, "#b05c08"), (170, "#3d1c00")),
        },
        "dark": {
            "verde": ((0, "#178a50"), (8, "#3fb56b"), (15, "#cdc24f"), (25, "#e08a35"), (35, "#d43d3d"), (50, "#bd2850"), (170, "#8a3fa8")),
            "azul": ((0, "#6db3ff"), (8, "#2a62b0"), (15, "#4b4b4f"), (25, "#842f35"), (35, "#c43f45"), (50, "#ec6c69"), (170, "#ffe0db")),
            "daltonismo": ((0, "#7cc0ff"), (8, "#2d6cae"), (15, "#4b4b4f"), (25, "#7d5412"), (35, "#b9791c"), (50, "#e3a23c"), (170, "#fff1d6")),
        },
    },
}
RANGO_T = (0, 40)


def nombre(tema: str | None) -> str:
    return tema if tema in PALETAS else "light"


def nombre_estilo(estilo: str | None) -> str:
    return estilo if estilo in ESTILOS else "verde"


def paleta(tema: str | None) -> dict:
    return PALETAS[nombre(tema)]


def campo(cual: str, tema: str | None = None, estilo: str | None = None) -> tuple[tuple[float, str], ...]:
    return CAMPOS[cual][nombre(tema)][nombre_estilo(estilo)]


def escala(cual: str, tema: str | None = None, estilo: str | None = None) -> list[list]:
    """Los colores de un campo como los pide Plotly: de 0 a 1."""
    c = campo(cual, tema, estilo)
    return [[(v - c[0][0]) / (c[-1][0] - c[0][0]), color] for v, color in c]


def color_condicion(cond: str, tema: str | None = None, estilo: str | None = None) -> str:
    colores = _CONDICION_DALTONISMO if nombre_estilo(estilo) == "daltonismo" else _CONDICION
    return colores[nombre(tema)].get(cond, SIN_DATO)


def _color_en(c: tuple[tuple[float, str], ...], v: float) -> str:
    i = min(max(bisect_right([x for x, _ in c], v), 1), len(c) - 1)
    (x0, a), (x1, b) = c[i - 1], c[i]
    f = (v - x0) / (x1 - x0)
    return "#" + "".join(f"{round(int(a[j:j + 2], 16) * (1 - f) + int(b[j:j + 2], 16) * f):02x}" for j in (1, 3, 5))


def css_colores() -> str:
    """Las variables `--c-*` (condiciones) y `--t-0` a `--t-40` (temperatura, grado a grado) de cada tema y estilo."""
    out = []
    for t in PALETAS:
        for e in ESTILOS:
            variables = "".join(f"--c-{c.lower()}:{color_condicion(c, t, e)};" for c in CLAVES_EPA)
            variables += "".join(f"--t-{v}:{_color_en(campo('temp', t, e), v)};" for v in range(RANGO_T[0], RANGO_T[1] + 1))
            # el estilo va en la raíz y también en cada muestra del menú, que enseña el suyo
            out.append(f'[data-theme="{t}"][data-estilo="{e}"],[data-theme="{t}"] [data-estilo="{e}"],'
                       f'[data-estilo="{e}"] [data-theme="{t}"]{{{variables}}}')
    return "".join(out)

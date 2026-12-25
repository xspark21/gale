"""Colores de Plotly y de las condiciones GEC. Deben coincidir con la paleta de assets/css/00-tokens.css."""
from __future__ import annotations

FUENTE = "-apple-system, BlinkMacSystemFont, 'SF Pro Text', Inter, system-ui, sans-serif"

PALETAS = {
    "light": {"bg": "#ffffff", "fg": "#1c1c1e", "muted": "#636366", "line": "rgba(60,60,67,.12)",
              "accent": "#0062cc", "borde_comuna": "rgba(60,60,67,.5)", "mapa": "carto-positron",
              "relleno": 0.38, "medido": 0.5, "estimado": 0.2},
    "dark": {"bg": "#1c1c1e", "fg": "#f2f2f7", "muted": "#a1a1a6", "line": "rgba(120,120,128,.24)",
             "accent": "#5aaaff", "borde_comuna": "rgba(255,255,255,.42)", "mapa": "carto-darkmatter",
             "relleno": 0.42, "medido": 0.5, "estimado": 0.2},
}

COLORES_CONDICION = {
    "light": {"Bueno": "#248a3d", "Regular": "#b28600", "Alerta": "#d9690a",
              "Preemergencia": "#d70015", "Emergencia": "#8944ab", "Peligroso": "#7e0023"},
    "dark": {"Bueno": "#30d158", "Regular": "#ffd60a", "Alerta": "#ff9f0a",
             "Preemergencia": "#ff453a", "Emergencia": "#bf5af2", "Peligroso": "#c2185b"},
}
# «Peligroso» solo existe en la escala de la EPA, que tiene seis niveles
CLAVES_EPA = tuple(COLORES_CONDICION["light"])
SIN_DATO = "#8e8e93"

def nombre(tema: str | None) -> str:
    return tema if tema in PALETAS else "light"


def paleta(tema: str | None) -> dict:
    return PALETAS[nombre(tema)]


def color_condicion(cond: str, tema: str | None = None) -> str:
    return COLORES_CONDICION[nombre(tema)].get(cond, SIN_DATO)


def css_condiciones() -> str:
    def variables(tema: str) -> str:
        return "".join(f"--c-{c.lower()}:{color_condicion(c, tema)};" for c in CLAVES_EPA)

    return (f':root,[data-theme="light"]{{{variables("light")}}}'
            f':root[data-theme="dark"],[data-theme="dark"]{{{variables("dark")}}}')

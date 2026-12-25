"""La condición GEC junto a la guía de la OMS y el ICA de la EPA."""
from __future__ import annotations

from dataclasses import dataclass

from dash import html

from src.dominio import interpretacion as interp
from src.dominio.escalas import EPA_CATEGORIAS, EPA_CORTES, Escalas
from src.dominio.gec import CONDICIONES
from src.ui.components import table
from src.ui.tema import CLAVES_EPA

CLASES_EPA = tuple(f"c-{c.lower()}" for c in CLAVES_EPA)
MUNDO = "mundo"
NOTA = (
    "Chile: escala oficial GEC, que declara los episodios y solo mira MP10 y MP2,5. OMS: guías de 2021 (MP2,5 15 y "
    "MP10 45 µg/m³ en 24 h; ozono 51 ppb en 8 h), pensadas para proteger la salud y no para declarar episodios. EPA: "
    "índice de Estados Unidos (ICA o AQI) con los cortes vigentes desde 2024. Las tres usan aquí las mismas mediciones: "
    "MP de 24 h y ozono de las últimas 8 h. Otras apps pueden mostrar un ICA distinto si dan más peso a las últimas horas."
)


@dataclass(frozen=True)
class Lectura:
    """Cómo se nombra, se pinta y se aconseja un mismo aire en la escala elegida."""
    nombre: str
    detalle: str
    clase: str
    titular: str
    consejo: str
    niveles: tuple[tuple[str, str], ...]
    activo: int


def leer(cond: str, esc: Escalas | None, escala: str | None = None) -> Lectura:
    if escala == MUNDO and esc:
        n = esc.epa.nivel
        return Lectura(esc.epa.categoria, texto_ica(esc), CLASES_EPA[n], interp.titular_epa(esc),
                       interp.CONSEJO_EPA[n], tuple(zip(EPA_CATEGORIAS, CLASES_EPA)), n)
    return Lectura(interp.NOMBRES[cond], f"nivel {cond}", f"c-{cond.lower()}", interp.titular(cond, esc),
                   interp.nivel_consejo(cond, esc), tuple((c, f"c-{c.lower()}") for c in CONDICIONES),
                   CONDICIONES.index(cond))


def comp_niveles(lec: Lectura) -> html.Ol:
    return html.Ol([html.Li(html.Span(n), className=c + (" is-active" if i == lec.activo else ""), title=n,
                            **({"aria-current": "true"} if i == lec.activo else {}))
                    for i, (n, c) in enumerate(lec.niveles)], className="bl-scale")


def texto_ica(esc: Escalas) -> str:
    return f"ICA {'más de 300' if esc.epa.ica == 301 else esc.epa.ica}"


def texto_oms(esc: Escalas) -> str:
    o = esc.oms
    if not o.supera:
        return "Dentro de la guía"
    veces = f"{o.veces:.1f}".replace(".", ",")
    return f"Sobre la guía · {o.determinante}" if veces == "1,0" else f"{veces} veces la guía · {o.determinante}"


def texto_epa(esc: Escalas) -> str:
    return f"{esc.epa.categoria} · {texto_ica(esc)}"


def _fila(escala: str, valor: str, clase: str, title: str) -> html.Li:
    return html.Li([html.Span(escala, className="esc-k"), html.Span(className=f"punto-cond {clase}".strip()),
                    html.Span(valor, className="esc-v")], title=title)


def comp_escalas(cond: str, esc: Escalas | None) -> html.Ul | None:
    if esc is None:
        return None
    return html.Ul([
        _fila("Chile", cond, f"c-{cond.lower()}", "Escala oficial GEC: MP10 y MP2,5 de 24 h"),
        _fila("OMS", texto_oms(esc), "is-sobre" if esc.oms.supera else "is-dentro",
              f"Guías OMS 2021. El contaminante más alto respecto de su guía es {esc.oms.determinante}"),
        _fila("EE. UU.", texto_epa(esc), CLASES_EPA[esc.epa.nivel],
              f"Índice de la EPA (2024). Determina {esc.epa.determinante}"),
    ], className="escalas", **{"aria-label": "El mismo aire en tres escalas"})


def tabla_epa() -> html.Div:
    def tramo(k: str, i: int) -> str:
        cortes, paso = EPA_CORTES[k], 0.1 if k == "pm25" else 1
        previo = cortes[i - 1] + paso if i else 0
        texto = f"≥ {previo:g}" if i == len(EPA_CATEGORIAS) - 1 else f"{previo:g} a {cortes[i]:g}"
        return texto.replace(".", ",")

    return table(["Categoría EPA", "MP2,5 · 24 h", "MP10 · 24 h", "O₃ · 8 h"],
                 [[c, *(tramo(k, i) for k in ("pm25", "pm10", "o3"))] for i, c in enumerate(EPA_CATEGORIAS)])

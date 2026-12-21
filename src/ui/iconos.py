from __future__ import annotations

from dash import html

CIELO = {"Despejado": "sol", "Parcialmente nublado": "parcial", "Nublado": "nube", "Lluvia": "lluvia", "Nieve": "nieve"}


def icono(nombre: str, cls: str = "", style: dict | None = None) -> html.Span:
    return html.Span(className=f"ico ico-{nombre} {cls}".strip(), style=style, **{"aria-hidden": "true"})


def boton(nombre: str, titulo: str, cls: str = "", **attrs) -> html.Button:
    return html.Button(icono(nombre), className=f"btn-ico {cls}".strip(), type="button", title=titulo,
                       **{"aria-label": titulo, **attrs})

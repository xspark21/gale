"""Modo de lectura de la app unificada: «En lenguaje diario» o «Detalle técnico».

El modo vive en un dcc.Store (storage_type="session") con id "modo"; las páginas lo reciben como Input("modo", "data").
El control segmentado se inserta en la barra de navegación (.nav-right) sin tocar src/layout.py."""
from __future__ import annotations

import logging

from dash import Input, Output, State, ctx, dcc, html, no_update

log = logging.getLogger("modo")
MODOS = {"usual": "En lenguaje diario", "tecnico": "Detalle técnico"}
DEFECTO = "usual"


def normalizar(modo) -> str:
    return modo if modo in MODOS else DEFECTO


def store():
    return dcc.Store(id="modo", storage_type="session", data=DEFECTO)


def flag():
    return html.Div(id="modo-flag", className="modo-flag")  # oculto: el callback del navegador publica html[data-modo]


def _clases_y_aria(modo: str):
    es_usual = normalizar(modo) == "usual"
    return (
        "ed-seg-btn is-active" if es_usual else "ed-seg-btn",
        "ed-seg-btn" if es_usual else "ed-seg-btn is-active",
        "true" if es_usual else "false",
        "false" if es_usual else "true",
    )


def control():
    cls_u, cls_t, aria_u, aria_t = _clases_y_aria(DEFECTO)
    return html.Div(
        [
            html.Button(
                MODOS["usual"],
                id="btn-modo-usual",
                type="button",
                n_clicks=0,
                className=cls_u,
                **{"aria-pressed": aria_u},
            ),
            html.Button(
                MODOS["tecnico"],
                id="btn-modo-tecnico",
                type="button",
                n_clicks=0,
                className=cls_t,
                **{"aria-pressed": aria_t},
            ),
        ],
        id="modo-sel",
        className="modo-control ed-seg",
        role="group",
        **{"aria-label": "Modo de lectura"},
    )


def _buscar(nodo, clase: str):
    if isinstance(nodo, (list, tuple)):
        for n in nodo:
            r = _buscar(n, clase)
            if r is not None:
                return r
        return None
    if not hasattr(nodo, "children"):
        return None
    if clase in str(getattr(nodo, "className", "") or "").split():
        return nodo
    return _buscar(nodo.children, clase)


def _como_lista(nodo):
    ch = nodo.children
    nodo.children = [] if ch is None else (ch if isinstance(ch, list) else [ch])
    return nodo.children


def integrar(layout):
    """Añade el Store y el flag al layout general. Ya no inyecta el control visual."""
    destino = _buscar(layout, "nav-right")
    if destino is not None:
        extra = [store(), flag()]
    else:
        extra = [store(), flag()]
    if not hasattr(layout, "children"):
        return html.Div([layout, *extra])
    _como_lista(layout).extend(extra)
    return layout


def registrar(app):
    @app.callback(
        Output("modo", "data"),
        Output("detail-toggle", "className"),
        Input("detail-toggle", "n_clicks"),
        State("modo", "data"),
    )
    def _sincronizar(n_clicks, guardado):
        # El botón es el único que cambia el modo permanente
        if n_clicks:
            elegido = "usual" if normalizar(guardado) == "tecnico" else "tecnico"
        else:
            elegido = normalizar(guardado)

        cls_detail = "detail-toggle is-active" if elegido == "tecnico" else "detail-toggle"
        return elegido, cls_detail

    # Publica el modo en el HTML para que JS se entere
        # Esto inyecta data-modo="tecnico" o data-modo="usual" en la etiqueta <html>
    app.clientside_callback(
        "function(m){var v=(m==='tecnico')?'tecnico':'usual';document.documentElement.setAttribute('data-modo', v);return v;}",
        Output("modo-flag", "children"),
        Input("modo", "data"),
    )
    return app

def hechos(items: list[tuple[str, str, str]]) -> html.Div:
    """Renderiza pares (etiqueta, valor, detalle) en una grilla editorial limpia de 2 columnas."""
    tarjetas = []
    for etiqueta, valor, detalle in items:
        tarjetas.append(
            html.Div(
                className="us-fact-item",
                children=[
                    html.Span(etiqueta, className="us-fact-label"),
                    html.Strong(valor, className="us-fact-val"),
                    html.Span(detalle, className="us-fact-sub"),
                ],
            )
        )
    return html.Div(tarjetas, className="us-facts-grid")
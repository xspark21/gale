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
    """Añade el Store y el control segmentado al layout general: va al inicio de `.nav-right`."""
    destino = _buscar(layout, "nav-right")
    if destino is not None:
        _como_lista(destino).insert(0, control())
        extra = [store(), flag()]
    else:
        log.warning("No encontré .nav-right en el layout: el control de modo va en una barra propia.")
        extra = [html.Div(control(), className="modo-bar"), store(), flag()]
    if not hasattr(layout, "children"):
        return html.Div([layout, *extra])
    _como_lista(layout).extend(extra)
    return layout


def registrar(app):
    @app.callback(
        Output("modo", "data"),
        Output("btn-modo-usual", "className"),
        Output("btn-modo-tecnico", "className"),
        Output("btn-modo-usual", "aria-pressed"),
        Output("btn-modo-tecnico", "aria-pressed"),
        Output("detail-toggle", "className"),      # NUEVO: Sincroniza el botón Detalle
        Input("btn-modo-usual", "n_clicks"),
        Input("btn-modo-tecnico", "n_clicks"),
        Input("detail-toggle", "n_clicks"),        # NUEVO: Escucha el botón Detalle
        State("modo", "data"),
    )
    def _sincronizar(_n_usual, _n_tec, _n_detail, guardado):
        trig = ctx.triggered_id
        if trig == "btn-modo-usual":
            elegido = "usual"
        elif trig == "btn-modo-tecnico":
            elegido = "tecnico"
        elif trig == "detail-toggle":
            # Si presiona "Detalle", alterna entre técnico y usual
            elegido = "usual" if normalizar(guardado) == "tecnico" else "tecnico"
        else:
            elegido = normalizar(guardado)

        cls_u, cls_t, aria_u, aria_t = _clases_y_aria(elegido)
        
        # Sincroniza el botón Detalle visualmente
        cls_detail = "detail-toggle is-active" if elegido == "tecnico" else "detail-toggle"

        if trig in ("btn-modo-usual", "btn-modo-tecnico", "detail-toggle"):
            out_modo = elegido
        else:
            out_modo = elegido if guardado != elegido else no_update

        return out_modo, cls_u, cls_t, aria_u, aria_t, cls_detail

    app.clientside_callback(
        "function(m){var v=(m==='tecnico')?'tecnico':'usual';document.documentElement.dataset.modo=v;return v;}",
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
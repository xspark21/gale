from __future__ import annotations

from dash import Input, Output, State, html

MODOS = {"usual": "En lenguaje diario", "tecnico": "Detalle técnico"}
DEFECTO = "usual"


def normalizar(modo) -> str:
    return modo if modo in MODOS else DEFECTO


def registrar(app):
    @app.callback(
        Output("modo", "data"),
        Output("detail-toggle", "className"),
        Input("detail-toggle", "n_clicks"),
        State("modo", "data"),
    )
    def _sincronizar(n_clicks, guardado):
        elegido = normalizar(guardado)
        if n_clicks:
            elegido = "usual" if elegido == "tecnico" else "tecnico"
        return elegido, "detail-toggle is-active" if elegido == "tecnico" else "detail-toggle"

    app.clientside_callback(
        "function(m){var v=(m==='tecnico')?'tecnico':'usual';document.documentElement.setAttribute('data-modo', v);return v;}",
        Output("modo-flag", "children"),
        Input("modo", "data"),
    )


def hechos(items: list[tuple[str, str, str]]) -> html.Div:
    return html.Div(
        [html.Div([html.Span(e, className="us-fact-label"), html.Strong(v, className="us-fact-val"),
                   html.Span(d, className="us-fact-sub")], className="us-fact-item")
         for e, v, d in items],
        className="us-facts-grid",
    )

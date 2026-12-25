from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from dash import get_relative_path, html

from src.datos import series
from src.datos.geo import encuadre, main_body, normalizar, version_poligonos
from src.datos.viento import vectores
from src.dominio import clima_comunal, comuna, estacion, gases, gec
from src.dominio import interpretacion as interp
from src.dominio.escalas import EPA_CATEGORIAS, comparar
from src.dominio.lugares import PAIS, region_de
from src.ui import tema
from src.ui.escalas import MUNDO
from src.ui.iconos import icono
from src.ui.tema import CLAVES_EPA, FUENTE

ESCALA_TEMPERATURA = [
    [0.00, "#102a83"], [0.15, "#1f6feb"], [0.30, "#38bdf8"], [0.45, "#34d399"],
    [0.60, "#a3e635"], [0.75, "#f59e0b"], [0.90, "#ea580c"], [1.00, "#dc2626"],
]
RANGO_T = (0, 35)
CHILE_CONTINENTAL = [-75.8, -56.0, -66.3, -17.4]  # sin las islas del Pacífico, que dejarían el país diminuto
ESCALA_OZONO = [[0.0, "#e0f2fe"], [0.35, "#7dd3fc"], [0.6, "#a78bfa"], [0.8, "#7c3aed"], [1.0, "#4c1d95"]]
TRANSPARENTE = [[0, "rgba(0,0,0,0)"], [1, "rgba(0,0,0,0)"]]
# capas de los dos estilos de CARTO: el color va debajo de las calles; los límites, encima, porque suelen ir por avenidas
BAJO_CALLES = "tunnel_service_case"
BAJO_NOMBRES = "watername_ocean"


def _layout(fig: go.Figure, nombre_tema: str | None, centro: dict, zoom: float, revision: str) -> go.Figure:
    p = tema.paleta(nombre_tema)
    fig.update_layout(
        map={"style": p["mapa"], "center": centro, "zoom": zoom},
        margin={"l": 0, "r": 0, "t": 0, "b": 0},
        paper_bgcolor="rgba(0,0,0,0)",
        showlegend=False,
        font={"family": FUENTE, "color": p["fg"], "size": 11},
        hoverlabel={"bgcolor": p["bg"], "bordercolor": p["line"], "font": {"family": FUENTE, "color": p["fg"], "size": 12}},
        uirevision=revision,
    )
    return fig


def _limites(comunas: pd.DataFrame, geometria: str, p: dict) -> go.Choroplethmap:
    return go.Choroplethmap(
        geojson=geometria, locations=comunas["comuna"].map(normalizar), z=[0] * len(comunas), colorscale=TRANSPARENTE,
        showscale=False, below=BAJO_NOMBRES, marker={"line": {"width": 1, "color": p["borde_comuna"]}},
        hoverinfo="none", meta="co",
    )


def _relleno(claves: pd.Series, z: pd.Series, geometria: str, opacidad: float, **escala) -> go.Choroplethmap:
    return go.Choroplethmap(
        geojson=geometria, locations=claves, z=z, showscale=False, below=BAJO_CALLES,
        marker={"opacity": opacidad, "line": {"width": 0}}, hoverinfo="none", meta="co", **escala,
    )


def mapa_temperatura(comunas: pd.DataFrame, latest: pd.DataFrame, geometria: str, nombre_tema: str | None) -> go.Figure:
    p = tema.paleta(nombre_tema)
    fig = go.Figure()
    if not comunas.empty and "T" in comunas:
        fig.add_trace(_limites(comunas, geometria, p))
        fig.add_trace(_relleno(comunas["comuna"].map(normalizar), comunas["T"], geometria, p["relleno"],
                               zmin=RANGO_T[0], zmax=RANGO_T[1], colorscale=ESCALA_TEMPERATURA))
    st = latest.dropna(subset=["lat", "lon", "temp"]) if not latest.empty else latest
    if not st.empty:
        fig.add_trace(go.Scattermap(
            lat=st["lat"], lon=st["lon"], mode="markers+text", customdata=st["estacion"].tolist(), meta="est",
            marker={"size": 12, "color": st["temp"].tolist(), "colorscale": ESCALA_TEMPERATURA,
                    "cmin": RANGO_T[0], "cmax": RANGO_T[1]},
            text=[f"{t:.1f}°" for t in st["temp"]], textposition="top center",
            textfont={"size": 11, "color": p["fg"]}, hoverinfo="none",
        ))
    return fig


def mapa_gec(comunas: pd.DataFrame, latest: pd.DataFrame, cond24: pd.DataFrame, estimadas: pd.DataFrame,
             geometria: str, nombre_tema: str | None, claves: tuple[str, ...] = gec.CONDICIONES) -> go.Figure:
    p = tema.paleta(nombre_tema)
    fig = go.Figure()
    n = len(claves)
    escala = [[s, tema.color_condicion(c, nombre_tema)] for i, c in enumerate(claves) for s in (i / n, (i + 1) / n)]
    niveles = {"zmin": -0.5, "zmax": n - 0.5, "colorscale": escala}
    if not comunas.empty:
        fig.add_trace(_limites(comunas, geometria, p))
    est = estimadas.dropna(subset=["est_cond"]) if not estimadas.empty else estimadas
    if not est.empty:
        fig.add_trace(_relleno(est["comuna"].map(normalizar), est["est_cond"].map(claves.index), geometria,
                               p["estimado"], **niveles))
    st = latest.dropna(subset=["lat", "lon"]) if not latest.empty else latest
    st = st[st["estacion"].isin(cond24.index)] if not st.empty else st
    if not st.empty:
        nivel = st["estacion"].map(cond24["nivel"])
        # si una comuna tiene varias estaciones, se pinta con la peor
        peor = (st.assign(clave=st["comuna"].map(normalizar), nivel=nivel).sort_values("nivel")
                .drop_duplicates("clave", keep="last"))
        fig.add_trace(_relleno(peor["clave"], peor["nivel"], geometria, p["medido"], **niveles))
    if not st.empty:
        colores = [tema.color_condicion(c, nombre_tema) for c in st["estacion"].map(cond24["cond"])]
        fig.add_trace(go.Scattermap(lat=st["lat"], lon=st["lon"], mode="markers",
                                    marker={"size": 11, "color": p["fg"], "opacity": 0.7}, hoverinfo="skip"))
        fig.add_trace(go.Scattermap(lat=st["lat"], lon=st["lon"], mode="markers", marker={"size": 8, "color": colores},
                                    customdata=st["estacion"].tolist(), hoverinfo="none", meta="est"))
    return fig


def mapa_ozono(comunas: pd.DataFrame, gases_df: pd.DataFrame, guia: float, geometria: str,
               nombre_tema: str | None) -> go.Figure:
    p = tema.paleta(nombre_tema)
    fig = go.Figure()
    if not comunas.empty:
        fig.add_trace(_limites(comunas, geometria, p))
    st = gases_df.dropna(subset=["lat", "lon"]) if not gases_df.empty else gases_df
    if st.empty:
        return fig
    sin = st[st["o3"].isna()]
    con = st[st["o3"].notna()]
    fig.add_trace(go.Scattermap(
        lat=sin["lat"], lon=sin["lon"], mode="markers", marker={"size": 8, "color": p["muted"], "opacity": 0.5},
        customdata=sin["estacion"].tolist(), hoverinfo="none", meta="est",
    ))
    fig.add_trace(go.Scattermap(
        lat=con["lat"], lon=con["lon"], mode="markers+text",
        marker={"size": 17, "color": con["o3"].tolist(), "colorscale": ESCALA_OZONO, "cmin": 0, "cmax": guia * 1.2},
        text=[f"{v:.0f}" for v in con["o3"]], textposition="top center", textfont={"size": 11, "color": p["fg"]},
        customdata=con["estacion"].tolist(), hoverinfo="none", meta="est",
    ))
    return fig


def color_transmision(estado: str, nombre_tema: str | None) -> str:
    p = tema.paleta(nombre_tema)
    return {"al día": p["fg"], "atrasada": tema.color_condicion("Alerta", nombre_tema)}.get(estado, p["muted"])


def mapa_estaciones(comunas: pd.DataFrame, red: pd.DataFrame, geometria: str, nombre_tema: str | None) -> go.Figure:
    p = tema.paleta(nombre_tema)
    fig = go.Figure()
    if not comunas.empty:
        fig.add_trace(_limites(comunas, geometria, p))
    st = red.dropna(subset=["lat", "lon"]) if not red.empty else red
    for estado in ("sin datos", "atrasada", "al día"):
        g = st[st["estado"] == estado] if not st.empty else st
        if g.empty:
            continue
        cortos = g["estacion"].str.replace(r"\s*\(Acreditada\)", "", regex=True)
        texto = [n if estado == "al día" else f"{n} · {'sin datos' if pd.isna(a) else f'{a:.0f} h'}"
                 for n, a in zip(cortos, g["atraso_h"])]
        fig.add_trace(go.Scattermap(
            lat=g["lat"], lon=g["lon"], mode="markers+text", text=texto, textposition="top center",
            textfont={"size": 11, "color": p["fg"] if estado != "sin datos" else p["muted"]},
            marker={"size": 13, "color": color_transmision(estado, nombre_tema), "opacity": 0.5 if estado == "sin datos" else 1},
            customdata=g["estacion"].tolist(), hoverinfo="none", meta="est",
        ))
    return fig


def mapa_lugares(puntos: list[dict], nombre_tema: str | None, sel: str | None = None,
                 centro_vacio: tuple[float, float] | None = None) -> go.Figure:
    p = tema.paleta(nombre_tema)
    if not puntos:
        fig = go.Figure(go.Scattermap(lat=[], lon=[], mode="markers", meta="lugares"))
        lat, lon = centro_vacio or (-33.45, -70.65)
        return _layout(fig, nombre_tema, {"lat": lat, "lon": lon}, 10.5, "lugares")
    df = pd.DataFrame(puntos)
    tam = 12 + 14 * np.sqrt(df["visitas"] / df["visitas"].max())
    fig = go.Figure()
    elegido = df["clave"] == sel
    if elegido.any():
        fig.add_trace(go.Scattermap(lat=df.loc[elegido, "lat"], lon=df.loc[elegido, "lon"], mode="markers",
                                    marker={"size": tam[elegido] + 9, "color": p["fg"]}, hoverinfo="skip", meta="sel"))
    visitas = np.where(df["visitas"] == 1, "1 visita", df["visitas"].astype(str) + " visitas")
    fig.add_trace(go.Scattermap(
        lat=df["lat"], lon=df["lon"], mode="markers", meta="lugares",
        marker={"size": tam, "color": p["accent"], "opacity": 0.9},
        customdata=np.column_stack([df["clave"], df["lugar"], visitas, df["ultima"], df["actividades"], df["cod"]]),
        hovertemplate="<b>%{customdata[1]}</b><br>%{customdata[2]} · la última %{customdata[3]}"
                      "<br>%{customdata[4]}<extra></extra>",
    ))
    # Plotly separa el texto según el tamaño del marcador de su traza: uno invisible deja la etiqueta sobre el círculo
    separacion = 100 * ((float(tam.max()) / 2 + 3) / 11 - 0.5)
    fig.add_trace(go.Scattermap(
        lat=df["lat"], lon=df["lon"], mode="markers+text", text=df["lugar"].str.split(",").str[0],
        textposition="top center", textfont={"size": 11, "color": p["fg"]},
        marker={"size": separacion, "opacity": 0}, hoverinfo="skip", meta="etiquetas",
    ))
    centro, zoom = encuadre(df["lat"], df["lon"], zoom_max=12.5)
    return _layout(fig, nombre_tema, centro, zoom, "lugares")


def _lineas(rutas: list[dict]) -> tuple[list, list, list]:
    lat: list = []
    lon: list = []
    ids: list = []
    for r in rutas:
        for linea in r["lineas"]:
            lat += [p[0] for p in linea] + [None]
            lon += [p[1] for p in linea] + [None]
            ids += [r["id"]] * len(linea) + [None]
    return lat, lon, ids


def mapa_rutas(rutas: list[dict], nombre_tema: str | None, sel: str | None = None) -> go.Figure:
    p = tema.paleta(nombre_tema)
    fig = go.Figure()
    otras = [r for r in rutas if r["id"] != sel]
    elegidas = [r for r in rutas if r["id"] == sel]
    for grupo, meta, color, ancho in ((otras, "rutas", p["muted"], 3), (elegidas, "ruta-sel", p["accent"], 5)):
        if not grupo:
            continue
        lat, lon, ids = _lineas(grupo)
        nombres = {r["id"]: r["nombre"] for r in grupo}
        fig.add_trace(go.Scattermap(
            lat=lat, lon=lon, mode="lines", meta=meta, line={"color": color, "width": ancho},
            customdata=[[i] for i in ids], text=[nombres.get(i, "") for i in ids],
            hovertemplate="<b>%{text}</b><extra></extra>", connectgaps=False,
        ))
    if rutas:
        df = pd.DataFrame({"id": [r["id"] for r in rutas], "lat": [r["inicio"][0] for r in rutas],
                           "lon": [r["inicio"][1] for r in rutas], "nombre": [r["nombre"] for r in rutas],
                           "detalle": [r["detalle"] for r in rutas]})
        es_sel = df["id"] == sel
        fig.add_trace(go.Scattermap(
            lat=df["lat"], lon=df["lon"], mode="markers", meta="rutas-inicio",
            marker={"size": np.where(es_sel, 14, 10), "color": np.where(es_sel, p["accent"], p["fg"])},
            customdata=df[["id", "nombre", "detalle"]].to_numpy(),
            hovertemplate="<b>%{customdata[1]}</b><br>%{customdata[2]}<extra>inicio</extra>",
        ))
        centro, zoom = encuadre(df["lat"], df["lon"], zoom_max=12.0)
    else:
        centro, zoom = {"lat": -33.45, "lon": -70.55}, 10.0
    return _layout(fig, nombre_tema, centro, zoom, "rutas")


def _gradiente(escala: list, ticks: list[str], titulo: str) -> html.Div:
    pasos = ", ".join(f"{c} {v * 100:.0f}%" for v, c in escala)
    return html.Div([
        html.Div(titulo, className="ley-titulo"),
        html.Div(className="ley-barra", style={"background": f"linear-gradient(90deg, {pasos})"}),
        html.Div([html.Span(t) for t in ticks], className="ley-ticks"),
    ], className="ley-grad")


def _puntos(items: list[tuple[str, str]], titulo: str) -> html.Div:
    return html.Div([html.Div(titulo, className="ley-titulo"),
                     html.Div([html.Span([html.I(style={"background": c}), t], className="ley-punto") for t, c in items],
                              className="ley-puntos")], className="ley-grad")


def _leyenda(cuerpo, nota: str) -> html.Div:
    return html.Div([html.Button([icono("lista"), "Leyenda"], className="ley-abrir", type="button",
                                 title="Mostrar la leyenda (E)", **{"data-accion": "leyenda"}),
                     html.Button(icono("chevron"), className="btn-ico ley-cerrar", type="button",
                                 title="Esconder la leyenda (E)",
                                 **{"data-accion": "leyenda", "aria-label": "Esconder la leyenda"}),
                     cuerpo, html.Details([html.Summary("Cómo leer este mapa"), html.P(nota)], className="ley-nota")],
                    className="ley")


def leyenda_gec() -> html.Div:
    return _puntos([(interp.NOMBRES[c], f"var(--c-{c.lower()})") for c in gec.CONDICIONES], "Calidad del aire · escala chilena, 24 h")


def leyenda_epa() -> html.Div:
    return _puntos([(n, f"var(--c-{c.lower()})") for n, c in zip(EPA_CATEGORIAS, CLAVES_EPA)],
                   "Calidad del aire · índice de EE. UU. (EPA)")


def _en_epa(cond24: pd.DataFrame, estimadas: pd.DataFrame, o3: pd.Series) -> tuple[pd.DataFrame, pd.DataFrame]:
    def niveles(*columnas) -> list[int]:
        return [comparar(*v).epa.nivel for v in zip(*columnas)]

    if not cond24.empty:
        n = niveles(cond24["pm25"], cond24["pm10"], o3.reindex(cond24.index))
        cond24 = cond24.assign(nivel=n, cond=[CLAVES_EPA[i] for i in n])
    est = estimadas.dropna(subset=["est_cond"])
    est = est.assign(est_cond=[CLAVES_EPA[i] for i in niveles(est["est_pm25"], est["est_pm10"])])
    return cond24, est


CAPAS = {"temp": "Temperatura", "gec": "Aire", "o3": "Ozono", "est": "Estaciones"}
NOTA_TEMP = ("Temperatura de ahora en cada comuna (pronóstico Open-Meteo en su centro). Puntos: estaciones de "
             "monitoreo con su última medición. Las estelas avanzan hacia donde va el viento, más rápido mientras más fuerte sopla.")
NOTA_GEC = (
    "Color sólido: comunas con estación SINCA, con su promedio de 24 h clasificado en la escala oficial GEC, tal como "
    "lo publica el Ministerio del Medio Ambiente (puntos: las estaciones). Color tenue: estimación del modelo CAMS "
    "para las comunas sin estación; es una aproximación gruesa, no una medición. "
    "Al pasar por una comuna se ve también cómo queda frente a la guía de la OMS y en la escala de la EPA de EE. UU."
)
NOTA_EPA = (
    "Los mismos datos en el índice de la EPA de Estados Unidos (ICA o AQI), el que usa IQAir. Es más exigente que la "
    "escala chilena y también cuenta el ozono. Color sólido: comunas con estación SINCA, con su MP de 24 h y su ozono de "
    "8 h. Color tenue: estimación del modelo CAMS, solo con MP. IQAir da más peso a las últimas horas y suma sensores "
    "propios, así que puede marcar otro valor."
)
NOTA_OZONO = (
    f"Ozono promedio de las últimas 8 h en cada estación; en gris, las que no lo miden. Guía OMS: {gases.GUIA_O3} ppb "
    "en 8 h. No se emite directamente: se forma con sol a partir de NO₂ y compuestos orgánicos, y en el centro el NO "
    "del tráfico lo consume. Por eso suele ser mayor en la periferia y viento abajo, sobre todo en las tardes de verano."
)
NOTA_EST = (
    f"Cada punto es una estación SINCA. «Al día»: su último dato llegó con la red (hasta {estacion.ATRASO_TOLERADO_H} h "
    "de desfase, normal en SINCA). «Atrasada»: lleva horas sin enviar. «Sin datos»: nada en las últimas 24 h. "
    "Haz clic en una estación para ver qué mide y hora por hora qué envió."
)


def botones_capa(tipo: str) -> html.Div:
    return html.Div([html.Button(n, id={"type": tipo, "id": k}, className="seg", n_clicks=0, type="button",
                                 **{"data-capa": k, "aria-keyshortcuts": str(i)})
                     for i, (k, n) in enumerate(CAPAS.items(), start=1)], className="seg-group", role="group")


def de_capa(region: str | None, capa: str, nombre_tema: str | None, escala: str | None = None):
    if not region:
        return go.Figure(), None
    geo = clima_comunal.comunas_de(region)
    pais = region == PAIS
    df = comuna.mediciones(region)
    latest = series.latest_rows(df) if not df.empty else pd.DataFrame(columns=["estacion", "comuna", "lat", "lon", "temp"])
    marco = geo if not geo.empty else latest
    centro, zoom = encuadre(marco["lat"], marco["lon"]) if not marco.empty else ({"lat": -33.45, "lon": -70.66}, 8.0)
    geometria = get_relative_path(f"/geo/{PAIS if pais else region_de(region)}.json?v={version_poligonos(pais)}")
    meta = {"encuadre": None}
    if pais:
        meta["encuadre"] = CHILE_CONTINENTAL
    elif not marco.empty:
        m = marco[main_body(marco[["lat", "lon"]].astype(float))]
        meta["encuadre"] = [float(m["lon"].min()), float(m["lat"].min()), float(m["lon"].max()), float(m["lat"].max())]
    if capa == "gec":
        cond24 = gec.condiciones_24h(df) if not df.empty else pd.DataFrame(columns=["nivel", "cond"])
        estimadas = clima_comunal.aire_region(region)
        if escala == MUNDO:
            o3 = gases.recientes(df).set_index("estacion")["o3"] if not df.empty else pd.Series(dtype=float)
            cond24, estimadas = _en_epa(cond24, estimadas, o3)
            fig = mapa_gec(geo, latest, cond24, estimadas, geometria, nombre_tema, CLAVES_EPA)
            ley = _leyenda(leyenda_epa(), NOTA_EPA)
        else:
            fig = mapa_gec(geo, latest, cond24, estimadas, geometria, nombre_tema)
            ley = _leyenda(leyenda_gec(), NOTA_GEC)
    elif capa == "o3":
        fig = mapa_ozono(geo, gases.recientes(df) if not df.empty else pd.DataFrame(), gases.GUIA_O3, geometria,
                         nombre_tema)
        ley = _leyenda(_gradiente(ESCALA_OZONO, ["0", f"{gases.GUIA_O3:.0f}", f"{gases.GUIA_O3 * 1.2:.0f} ppb"],
                                  "Ozono · 8 h"), NOTA_OZONO)
    elif capa == "est":
        red = estacion.red()
        red = red[red["region"] == region] if not red.empty and not pais else red
        fig = mapa_estaciones(geo, red, geometria, nombre_tema)
        hasta = estacion.red_hasta()
        ley = _leyenda(_puntos([(e.capitalize(), color_transmision(e, nombre_tema)) for e in ("al día", "atrasada", "sin datos")],
                               f"Transmisión · red hasta {hasta:%H:%M}" if hasta else "Transmisión"), NOTA_EST)
    else:
        ahora = clima_comunal.ahora(region)
        fig = mapa_temperatura(ahora, latest, geometria, nombre_tema)
        meta["viento"] = vectores(ahora)
        ley = _leyenda(_gradiente(ESCALA_TEMPERATURA, [f"{RANGO_T[0]}°", "", "", f"{RANGO_T[1]} °C"], "Temperatura ahora"),
                       NOTA_TEMP)
    fig.update_traces(below="", selector={"type": "scattermap"})
    if pais:
        # a esta escala los nombres y valores se enciman y los límites taparían el color
        fig.update_traces(marker_line_width=0.3, selector=lambda t: t.type == "choroplethmap" and t.marker.line.width)
        for t in fig.select_traces(selector={"type": "scattermap"}):
            t.update(mode="markers", marker_size=t.marker.size * 0.55)
        centro, zoom = {"lat": -36.8, "lon": -71.0}, 3.2
    fig = _layout(fig, nombre_tema, centro, zoom, region)
    # visor.js encuadra con el tamaño real del visor
    fig.update_layout(meta=meta)
    return fig, ley

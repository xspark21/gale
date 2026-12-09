"""Mapa coroplético de la condición GEC por comuna (data/comunas_chile.geojson) y su leyenda."""
import json
import logging
import unicodedata
from functools import lru_cache

import numpy as np
import plotly.graph_objects as go
from dash import html

from src.boletin import gec
from src.paths import COMUNAS_GEOJSON, COMUNAS_SHP_DIR

log = logging.getLogger("choropleth")

_NEW = hasattr(go, "Choroplethmap")
_Choro = go.Choroplethmap if _NEW else go.Choroplethmapbox
_Scat = go.Scattermap if _NEW else go.Scattermapbox
_KEY = "map" if _NEW else "mapbox"

# Encuadres continentales por región para evitar que islas oceánicas (Juan Fernández / Rapa Nui)
# desplacen el mapa hacia el Pacífico.
_ENCUADRE_CONTINENTAL = {
    "region de valparaiso": ({"lat": -32.92, "lon": -71.15}, 8.2),
    "region metropolitana de santiago": ({"lat": -33.48, "lon": -70.68}, 9.1),
    "region metropolitana": ({"lat": -33.48, "lon": -70.68}, 9.1),
}


def _paths():
    return [COMUNAS_GEOJSON] if COMUNAS_GEOJSON.exists() else sorted(COMUNAS_SHP_DIR.glob("*.geojson"))


def _norm(s) -> str:
    return unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower().strip()


def _round(c):
    return round(c, 4) if isinstance(c, (int, float)) else [_round(x) for x in c]


def _flat(c):
    if isinstance(c[0], (int, float)):
        yield c
    else:
        for x in c:
            yield from _flat(x)


@lru_cache(maxsize=1)
def _load() -> tuple:
    feats = []
    for p in _paths():
        try:
            feats += json.loads(p.read_text(encoding="utf-8"))["features"]
        except Exception:
            log.exception("No se pudo leer %s", p)
    if not feats:
        log.error("Sin GeoJSON de comunas en %s", COMUNAS_GEOJSON)
    out = []
    for f in feats:
        p, g = f["properties"], f["geometry"]
        geom = {"type": g["type"], "coordinates": _round(g["coordinates"])}
        pts = np.array([c[:2] for c in _flat(geom["coordinates"])])
        out.append({
            "key": _norm(p["Comuna"]),
            "name": p["Comuna"],
            "region": _norm(p["Region"]),
            "clon": float(pts[:, 0].mean()),
            "clat": float(pts[:, 1].mean()),
            "geom": geom,
        })
    return tuple(out)


def _f0(v) -> str:
    return "–" if v != v else f"{v:.0f}"   # NaN: la estación no mide ese contaminante


#def _hover(name, g, aqi, est_from=None) -> str:
#    t = (
#        f"<b>{name}</b><br>{g['cond']} · MP2,5 {_f0(g['pm25'])} · MP10 {_f0(g['pm10'])} µg/m³ (24 h)"
#        f"<br>Determina: {g['det']} · ICA {int(round(aqi))}"
#    )
#    if est_from:
#        t += f"<br><i>Valor de la estación más cercana: {est_from}</i>"
#    return t


def _view(st, station, focus, region: str | None = None):
    if focus and focus.get("station") == station:
        row = st[st["estacion"] == station]
        if not row.empty:
            lon_sel = float(row["lon"].iloc[0])
            if lon_sel > -75.5:
                return {"lat": float(row["lat"].iloc[0]), "lon": lon_sel}, 9.2

    reg_norm = _norm(region or "")
    if reg_norm in _ENCUADRE_CONTINENTAL:
        return _ENCUADRE_CONTINENTAL[reg_norm]

    # Filtra estaciones insulares oceánicas (lon < -75.5, p. ej. Juan Fernández) del cálculo de bounding box
    cont = st[st["lon"] > -75.5]
    base = cont if not cont.empty else st
    la, lo = base["lat"].to_numpy(float), base["lon"].to_numpy(float)
    y0, y1 = float(la.min()), float(la.max())
    x0, x1 = float(lo.min()), float(lo.max())
    cy = (y0 + y1) / 2.0
    span_x, span_y = max(x1 - x0, 0.12), max(y1 - y0, 0.12)
    z = min(np.log2(360 / span_x), np.log2(260 * np.cos(np.radians(cy)) / span_y)) - 0.5
    return {"lat": float(cy), "lon": float((x0 + x1) / 2.0)}, float(min(max(z, 5.5), 10.5))


def _geo(feats):
    return {
        "type": "FeatureCollection",
        "features": [{"type": "Feature", "id": f["key"], "properties": {}, "geometry": f["geom"]} for f in feats],
    }


def choropleth_figure(latest, theme, station, focus, region, cond24):
    """`cond24`: salida de gec.condiciones_24h. `latest`: última medición (lat, lon, aqi)."""
    dark = theme == "dark"
    st = latest.dropna(subset=["aqi", "lat", "lon"])
    st = st[st["estacion"].isin(cond24.index)].reset_index(drop=True)
    fig = go.Figure()
    if st.empty:
        log.warning("choropleth_figure: sin estaciones con condición GEC (region=%s)", region)
        return fig

    allf = _load()
    # Datos reales (columna `comuna`): se pintan solo las comunas que TIENEN estación (la de peor condición si hay
    # varias) y no se rellena el resto con la más cercana: eso sería una estimación, y se hará aparte.
    por_comuna = "comuna" in st.columns
    if por_comuna:
        peor = st.assign(_n=st["estacion"].map(cond24["nivel"])).sort_values("_n", kind="stable")
        info = {_norm(r["comuna"]): r for _, r in peor.iterrows()}   # el último (mayor nivel) pisa a los anteriores
        feats = [f for f in allf if f["key"] in info]
    else:
        info = {_norm(r["estacion"]): r for _, r in st.iterrows()}
        feats = [f for f in allf if f["region"] == _norm(region or "")] or [f for f in allf if f["key"] in info]
        # Excluye polígonos insulares oceánicos para mantener foco continental limpio
        feats = [f for f in feats if f["clon"] > -75.5] or feats

    st_cont = st[st["lon"] > -75.5].reset_index(drop=True)
    st_ref = st_cont if not st_cont.empty else st

    la, lo = st_ref["lat"].to_numpy(float), st_ref["lon"].to_numpy(float)
    cos = np.cos(np.radians(la.mean()))
    ids, z, hov, cd = [], [], [], []
    for f in feats:
        r, src = info.get(f["key"]), None
        if r is None:
            i = int(np.argmin((la - f["clat"]) ** 2 + ((lo - f["clon"]) * cos) ** 2))
            r, src = st_ref.iloc[i], st_ref.iloc[i]["estacion"]
        g = cond24.loc[r["estacion"]]
        ids.append(f["key"])
        z.append(int(g["nivel"]))
        #hov.append(_hover(f["name"], g, r["aqi"], src))
        cd.append(r["estacion"])

    n = len(gec.CONDICIONES)
    scale = [[s, gec.color(c)] for i, c in enumerate(gec.CONDICIONES) for s in (i / n, (i + 1) / n)]
    line = {"color": "rgba(18,22,19,.85)" if dark else "rgba(255,255,255,.92)", "width": 0.7}
    if feats:
        fig.add_trace(_Choro(
            geojson=_geo(feats),
            locations=ids,
            z=z,
            zmin=-0.5,
            zmax=n - 0.5,
            colorscale=scale,
            showscale=False,
            marker={"opacity": 0.84, "line": line},
            hovertext=hov,
            hoverinfo="text",
            customdata=cd,
            name="Comunas",
        ))

    ink = "#000000" if dark else "#1c221a"
    fig.add_trace(_Scat(
        lat=la,
        lon=lo,
        mode="markers",
        marker={"size": 9, "color": ink, "opacity": 0.65},
        hoverinfo="skip",
        showlegend=False,
    ))
    fig.add_trace(_Scat(
        lat=la,
        lon=lo,
        mode="markers",
        marker={"size": 7 if por_comuna else 5.5,
                "color": [gec.color(cond24.loc[e, "cond"]) for e in st_ref["estacion"]] if por_comuna else "#ffffff"},
        #hovertext=[_hover(r["estacion"], cond24.loc[r["estacion"]], r["aqi"]) for _, r in st_ref.iterrows()],
        hoverinfo="text",
        customdata=st_ref["estacion"].tolist(),
        showlegend=False,
    ))

    sel = st_ref[st_ref["estacion"] == station]
    if not sel.empty:
        r = sel.iloc[0]
        g = cond24.loc[station]
        fig.add_trace(_Scat(
            lat=[r["lat"]],
            lon=[r["lon"]],
            mode="markers+text",
            marker={"size": 15, "color": "#49b380" if dark else "#275d43"},
            text=[f"{station} · {g['cond']}"],
            textposition="top center",
            textfont={"size": 12, "color": "#edf1eb" if dark else "#1c221a"},
            #hovertext=[_hover(station, g, r["aqi"])],
            hoverinfo="text",
            customdata=[station],
            showlegend=False,
        ))
        fig.add_trace(_Scat(
            lat=[r["lat"]],
            lon=[r["lon"]],
            mode="markers",
            marker={"size": 6, "color": "#ffffff"},
            hoverinfo="skip",
            showlegend=False,
        ))

    center, zoom = _view(st, station, focus, region)
    fig.update_layout(
        **{_KEY: {"style": "carto-darkmatter" if dark else "carto-positron", "center": center, "zoom": zoom}},
        margin={"l": 0, "r": 0, "t": 0, "b": 0},
        paper_bgcolor="rgba(0,0,0,0)",
        showlegend=False,
        uirevision=f"{region}|{(focus or {}).get('seq', 0)}",
        hoverlabel={
            "bgcolor": "#191f1b" if dark else "#ffffff",
            "bordercolor": "rgba(128,128,128,.4)",
            "font": {"color": "#edf1eb" if dark else "#1c221a", "size": 12},
        },
    )
    return fig


def legend():
    items = []
    for cond, rango in gec.rangos():
        sw_color = gec.color(cond)
        items.append(
            html.Div(
                [
                    html.Span(className="aqi-swatch", style={"backgroundColor": sw_color}),
                    html.B(cond),
                    html.Span(rango),
                ],
                className=f"aqi-legend-item c-{cond.lower()}",
            )
        )
    items.append(
        html.Div(
            [
                html.Span(className="aqi-swatch", style={"backgroundColor": gec.NEUTRO}),
                html.B("Sin dato"),
            ],
            className="aqi-legend-item",
        )
    )
    return html.Div(items, className="aqi-legend")
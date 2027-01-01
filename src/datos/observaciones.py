from __future__ import annotations

import logging
import threading
from contextlib import closing
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

import pandas as pd

from src.datos import simulacion
from src.datos.sqlite import abrir
from src.dominio.hora import TZ_SINCA, a_sinca, de_sinca, inicio_dia
from src.paths import OBS_DB

log = logging.getLogger(__name__)

COLUMNAS = ["key", "hora", "estacion", "comuna", "region", "lat", "lon",
            "pm10", "pm25", "o3", "no2", "T", "RH", "ws", "wd", "precip", "pres"]
_METEO = ("T", "RH", "ws", "wd", "precip", "pres")
_NUMEROS = ("pm10", "pm25", "o3", "no2", *_METEO)
_FORMATO_HORA = "%Y-%m-%d %H:%M:%S"

# `hora` va en el reloj de SINCA, sin horario de verano: en hora de Chile, al atrasar el reloj se pisarían dos mediciones
ESQUEMA = """
CREATE TABLE IF NOT EXISTS observaciones (
    key TEXT NOT NULL,
    hora TEXT NOT NULL,
    estacion TEXT NOT NULL,
    comuna TEXT,
    region TEXT NOT NULL,
    lat REAL,
    lon REAL,
    pm10 REAL,
    pm25 REAL,
    T REAL,
    RH REAL,
    ws REAL,
    wd REAL,
    precip REAL,
    pres REAL,
    o3 REAL,
    no2 REAL,
    PRIMARY KEY (key, hora)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS observaciones_hora ON observaciones(hora);
CREATE TABLE IF NOT EXISTS meta (clave TEXT PRIMARY KEY, valor INTEGER NOT NULL);
INSERT OR IGNORE INTO meta (clave, valor) VALUES ('version', 0);
"""

_preparadas: set[Path] = set()
_lock = threading.Lock()


def ruta() -> Path:
    return OBS_DB


def _conectar() -> closing:
    path = ruta()
    with _lock:
        if path not in _preparadas:
            with closing(abrir(path)) as con:
                con.execute("PRAGMA journal_mode = WAL")
                con.executescript(ESQUEMA)
                _agregar_columnas(con)
                _migrar_csv(con, path.with_suffix(".csv"))
                _corregir_desfase_sinca(con)
                _alinear_meteorologia(con)
            _preparadas.add(path)
    return closing(abrir(path))


def existe() -> bool:
    return ruta().exists() or ruta().with_suffix(".csv").exists()


def version() -> int:
    with _conectar() as con:
        return con.execute("SELECT valor FROM meta WHERE clave = 'version'").fetchone()[0]


def _texto(hora: pd.Timestamp) -> str:
    return a_sinca(pd.Series([hora])).iloc[0].strftime(_FORMATO_HORA)


def ultima_hora() -> pd.Timestamp | None:
    with _conectar() as con:
        v = con.execute("SELECT max(hora) FROM observaciones").fetchone()[0]
    return de_sinca(pd.Series([pd.Timestamp(v)])).iloc[0] if v else None


def antes_del_ultimo_mp25(horas: float) -> pd.DataFrame:
    df = _crudo_antes_del_ultimo_mp25(horas)
    esc = simulacion.escenario()
    return simulacion.escalar(df, parametros_simulados(version())) if esc else df


@lru_cache(maxsize=2)
def parametros_simulados(_version: int) -> simulacion.Parametros:
    esc = simulacion.escenario()
    return simulacion.parametros_para(_crudo_antes_del_ultimo_mp25(24), esc) if esc else {}


def _crudo_antes_del_ultimo_mp25(horas: float) -> pd.DataFrame:
    with _conectar() as con:
        fin = con.execute("SELECT max(hora) FROM observaciones WHERE pm25 IS NOT NULL").fetchone()[0]
        if fin is None:
            return pd.DataFrame(columns=COLUMNAS)
        corte = (pd.Timestamp(fin) - pd.Timedelta(hours=horas)).strftime(_FORMATO_HORA)
        df = pd.read_sql_query("SELECT * FROM observaciones WHERE hora > ?", con, params=(corte,))
    df["hora"] = de_sinca(pd.to_datetime(df["hora"]))
    return df.astype(dict.fromkeys(_NUMEROS, float))  # una columna sin ningún valor llega como texto


def promedios_dia(dia: date, min_horas: int) -> pd.DataFrame:
    """MP2,5 y MP10 de un día en cada estación: su última media móvil, que incluye al menos `min_horas` de ese día."""
    desde = inicio_dia(dia) + pd.Timedelta(hours=min_horas - 1)
    with _conectar() as con:
        df = pd.read_sql_query(
            "SELECT key, estacion, comuna, region, lat, lon, max(pm25, 0) AS pm25_24, max(pm10, 0) AS pm10_24 "
            "FROM observaciones WHERE hora >= ? AND hora < ? AND lat IS NOT NULL AND lon IS NOT NULL ORDER BY key, hora",
            con, params=(_texto(desde), _texto(inicio_dia(dia + timedelta(days=1)))))
    df = df.astype({"pm25_24": float, "pm10_24": float}).groupby("key", as_index=False).last()
    return df.dropna(subset=["pm25_24"]).drop(columns="key").reset_index(drop=True)


def _filas(df: pd.DataFrame) -> list[tuple]:
    df = df.reindex(columns=COLUMNAS).copy()
    df["key"] = df["key"].astype(str)
    df["hora"] = a_sinca(pd.to_datetime(df["hora"])).dt.strftime(_FORMATO_HORA)
    df = df.astype(object).where(df.notna(), None)
    return list(df.itertuples(index=False, name=None))


def _insertar(con, df: pd.DataFrame) -> None:
    # sin Open-Meteo la fila llega sin meteorología: no debe borrar la que ya estaba guardada
    cambios = ", ".join(f"{c} = coalesce(excluded.{c}, {c})" if c in _METEO else f"{c} = excluded.{c}"
                        for c in COLUMNAS if c not in ("key", "hora"))
    con.executemany(
        f"INSERT INTO observaciones ({', '.join(COLUMNAS)}) VALUES ({', '.join('?' * len(COLUMNAS))}) "
        f"ON CONFLICT (key, hora) DO UPDATE SET {cambios}",
        _filas(df),
    )
    con.execute("UPDATE meta SET valor = valor + 1 WHERE clave = 'version'")


def guardar(df: pd.DataFrame) -> dict:
    """Agrega o reemplaza mediciones; sin zona horaria, `hora` es la de Chile."""
    with _conectar() as con:
        con.execute("BEGIN IMMEDIATE")
        previas = con.execute("SELECT count(*) FROM observaciones").fetchone()[0]
        _insertar(con, df)
        total = con.execute("SELECT count(*) FROM observaciones").fetchone()[0]
        semana = _texto(df["hora"].max() - pd.Timedelta(days=7))
        recientes = {r[0] for r in con.execute("SELECT DISTINCT key FROM observaciones WHERE hora > ?", (semana,))}
        con.commit()
    activas = set(df.loc[df["pm25"].notna() | df["pm10"].notna(), "key"].astype(str))
    return {
        "filas_nuevas": total - previas,
        "filas_total": total,
        "estaciones_activas": len(activas),
        "estaciones_caidas": sorted(recientes - activas),
        "ultima_hora": str(df["hora"].max()),
    }


def _migrar_csv(con, origen: Path) -> None:
    con.execute("BEGIN IMMEDIATE")
    if not origen.exists() or con.execute("SELECT 1 FROM observaciones LIMIT 1").fetchone():
        con.rollback()
        return
    try:
        df = pd.read_csv(origen, dtype={"key": str})
    except (OSError, ValueError):
        con.rollback()
        log.exception("No se pudo leer %s para migrarlo", origen)
        return
    _insertar(con, df.assign(hora=pd.to_datetime(df["hora"]).dt.tz_localize(TZ_SINCA)))
    con.commit()
    destino = origen.with_suffix(".csv.migrado")
    origen.replace(destino)
    log.info("Observaciones migradas desde CSV: %d filas. El original quedó en %s", len(df), destino)


def _corregir_desfase_sinca(con) -> None:
    """Hasta 2026-12-17 se guardó el valor crudo de SINCA: medición + 10, y 0 para «no disponible»."""
    con.execute("BEGIN IMMEDIATE")
    if con.execute("SELECT 1 FROM meta WHERE clave = 'desfase_sinca'").fetchone():
        con.rollback()
        return
    corregidas = 0
    for col in ("pm10", "pm25"):
        corregidas += con.execute(
            f"UPDATE observaciones SET {col} = CASE WHEN {col} >= 10 THEN {col} - 10 END WHERE {col} IS NOT NULL"
        ).rowcount
    con.execute("INSERT INTO meta (clave, valor) VALUES ('desfase_sinca', 1)")
    con.execute("UPDATE meta SET valor = valor + 1 WHERE clave = 'version'")
    con.commit()
    if corregidas:
        log.info("Corregido el desfase de SINCA en %d valores de MP", corregidas)


def _alinear_meteorologia(con) -> None:
    """Hasta 2027-01-01 cada medición llevaba la meteorología de la misma hora escrita, que en verano es de una hora antes."""
    con.execute("BEGIN IMMEDIATE")
    if con.execute("SELECT 1 FROM meta WHERE clave = 'meteorologia_alineada'").fetchone():
        con.rollback()
        return
    columnas = ", ".join(_METEO)
    guardada = {(k, h): v for k, h, *v in con.execute(f"SELECT key, hora, {columnas} FROM observaciones")}
    if guardada:
        claves = pd.DataFrame(list(guardada), columns=["key", "hora"])
        claves["chile"] = de_sinca(pd.to_datetime(claves["hora"])).dt.strftime(_FORMATO_HORA)
        con.executemany(
            f"UPDATE observaciones SET ({columnas}) = ({', '.join('?' * len(_METEO))}) WHERE key = ? AND hora = ?",
            [(*guardada.get((k, chile), [None] * len(_METEO)), k, h)
             for k, h, chile in claves.itertuples(index=False) if chile != h])
    con.execute("INSERT INTO meta (clave, valor) VALUES ('meteorologia_alineada', 1)")
    con.execute("UPDATE meta SET valor = valor + 1 WHERE clave = 'version'")
    con.commit()


def _agregar_columnas(con) -> None:
    existentes = {r[1] for r in con.execute("PRAGMA table_info(observaciones)")}
    for col in ("o3", "no2"):
        if col not in existentes:
            con.execute(f"ALTER TABLE observaciones ADD COLUMN {col} REAL")
    con.commit()

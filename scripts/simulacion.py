import json

import numpy as np
import pandas as pd
from scipy.ndimage import gaussian_filter, shift
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import RidgeCV
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from src.paths import DATOS_SIMULADOS_CSV, METRICAS_JSON, SIMULADO

rng = np.random.default_rng(42)

N, DX, DAYS, H, NST = 32, 2.0, 75, 6, 14
T = 24 * DAYS


# ------------------------------------------------------------------
# 1. Dominio urbano
# ------------------------------------------------------------------

xs = (np.arange(N) + 0.5) * DX
X, Y = np.meshgrid(xs, xs)
c0 = xs.mean()
r = np.hypot(X - c0, Y - c0)

elev = 520 + 380 * (r / r.max()) ** 2 + 3 * gaussian_filter(
    rng.normal(0, 60, (N, N)), 3
)
en = (elev - elev.min()) / np.ptp(elev)

nrm = lambda a: a / a.max()

road = ((abs(Y - c0) < DX) | (abs(Y - X) < DX * 1.2)).astype(float)
e_traf = nrm(gaussian_filter(road, 1.0) * np.exp(-r / 30))

ind = np.zeros((N, N))
for i, j in [(8, 24), (24, 8), (26, 26)]:
    ind[i, j] = 1

e_ind = nrm(gaussian_filter(ind, 1.2))
e_res = nrm(
    np.exp(-(r / 18) ** 2)
    * (0.7 + 0.3 * nrm(gaussian_filter(rng.random((N, N)), 2)))
)


# ------------------------------------------------------------------
# 2. Meteorología simulada
# ------------------------------------------------------------------

def ar1(n, phi):
    e = rng.normal(0, np.sqrt(1 - phi**2), n)
    x = np.zeros(n)

    for i in range(1, n):
        x[i] = phi * x[i - 1] + e[i]

    return x


t = np.arange(T)
hr = t % 24

z = np.interp(t / 24, np.arange(DAYS), ar1(DAYS, 0.8))
diur = np.sin(2 * np.pi * (hr - 9) / 24)

Tair = 9 - 2.5 * z + 5 * diur + rng.normal(0, 0.5, T)

ws = np.clip(
    2.2 * np.exp(-0.35 * z) * (0.7 + 0.5 * diur)
    + rng.normal(0, 0.2, T),
    0.3,
    None
)

blh = np.clip(
    (120 + 700 * np.clip(np.sin(np.pi * (hr - 7) / 10), 0, None))
    * np.exp(-0.3 * z),
    80,
    None
)

wdir = np.deg2rad(225 + 40 * ar1(T, 0.98))
u, v = -ws * np.sin(wdir), -ws * np.cos(wdir)

rain = np.convolve(rng.random(T) < 0.012, np.ones(6), "same") > 0
precip = rain * rng.gamma(2, 0.8, T)

RH = np.clip(
    68 - 1.5 * (Tair - 9) + 8 * rng.normal(size=T) * 0.5 + 15 * rain,
    20,
    100
)

met = pd.DataFrame({
    "T": Tair,
    "RH": RH,
    "ws": ws,
    "u": u,
    "v": v,
    "blh": blh,
    "precip": precip,
    "hsin": np.sin(2 * np.pi * hr / 24),
    "hcos": np.cos(2 * np.pi * hr / 24),
    "weekend": ((t // 24) % 7 >= 5).astype(float)
})


# ------------------------------------------------------------------
# 3. Campo sintético de PM2.5
# ------------------------------------------------------------------

traf = (
    0.4
    + np.exp(-((hr - 8) / 1.5) ** 2)
    + 1.1 * np.exp(-((hr - 19) / 2) ** 2)
)
traf *= np.where(met.weekend > 0, 0.7, 1)

heat = (
    0.3
    + 1.2 * np.exp(-((hr - 20) / 2.5) ** 2)
    + 0.6 * np.exp(-((hr - 7) / 2) ** 2)
) * np.clip((14 - Tair) / 8, 0.1, 2)

BG = 10.0
C = np.full((N, N), 15.0)
fields = np.empty((T, N, N), dtype=np.float32)

for k in range(T):
    E = 1.6 * traf[k] * e_traf + 1.6 * heat[k] * e_res + 2.0 * e_ind

    trap = 1 + 0.8 * (1 - en) * (blh[k] < 250)

    C = shift(
        C,
        (
            0.4 * v[k] * 3.6 / DX * -1,
            0.4 * u[k] * 3.6 / DX
        ),
        order=1,
        mode="nearest"
    )

    C = gaussian_filter(C, 0.6)
    C = C * np.exp(-(0.01 + 0.15 * precip[k])) + BG * 0.03
    C += E * trap * (500 / blh[k]) / (0.5 + ws[k] / 2)

    C = np.clip(C, 1, None)
    fields[k] = C


# ------------------------------------------------------------------
# 4. Estaciones de monitoreo y observaciones
# ------------------------------------------------------------------

st = []

while len(st) < NST:
    c = rng.uniform(4, 60, 2)

    if all(np.hypot(*(c - s)) > 9 for s in st):
        st.append(c)

si = np.clip((np.array(st) / DX).astype(int), 0, N - 1)
st = (si + 0.5) * DX

obs = fields[:, si[:, 1], si[:, 0]] * rng.lognormal(
    0, 0.08, (T, NST)
)

G = np.c_[X.ravel(), Y.ravel()]

static_g = np.c_[
    elev.ravel(),
    e_traf.ravel(),
    e_ind.ravel(),
    e_res.ravel()
]

static_s = static_g[si[:, 1] * N + si[:, 0]]

mcols = list(met.columns)

cols = mcols + [
    "pm_idw_t",
    "pm_idw_t-6",
    "pm_idw_t-24",
    "elev",
    "e_traf",
    "e_ind",
    "e_res"
]


# ------------------------------------------------------------------
# 5. Interpolación y construcción de características
# ------------------------------------------------------------------

def idw(src, dst, p=2, loo=False):
    d = np.linalg.norm(dst[:, None] - src[None], axis=2)
    w = 1 / np.maximum(d, 0.5) ** p

    if loo:
        np.fill_diagonal(w, 0)

    return w / w.sum(1, keepdims=True)


def feats(ti, W, static, ob):
    m = np.tile(
        met.iloc[ti][mcols].values.astype(float),
        (len(static), 1)
    )

    return np.c_[
        m,
        W @ ob[ti],
        W @ ob[ti - 6],
        W @ ob[ti - 24],
        static
    ]


def dataset(ts, ob, W, static):
    Xf = np.vstack([feats(i, W, static, ob) for i in ts])
    y = np.concatenate([ob[i + H] for i in ts])

    return Xf, y


# ------------------------------------------------------------------
# 6. Entrenamiento y validación temporal
# ------------------------------------------------------------------

ts_all = np.arange(24, T - H)
split = int(0.75 * len(ts_all))

tr, te = ts_all[:split], ts_all[split:]

Wss = idw(st, st, loo=True)

Xtr, ytr = dataset(tr, obs, Wss, static_s)
Xte, yte = dataset(te, obs, Wss, static_s)


def hgb():
    return HistGradientBoostingRegressor(
        max_iter=400,
        learning_rate=0.05,
        max_leaf_nodes=15,
        random_state=0
    )


models = {
    "Persistencia (IDW t)": None,
    "Ridge": make_pipeline(
        StandardScaler(),
        RidgeCV(np.logspace(-2, 3, 10))
    ),
    "Gradient Boosting": hgb()
}

res = {}

for name, model in models.items():
    if model is None:
        p = Xte[:, cols.index("pm_idw_t")]
    else:
        model.fit(Xtr, np.log(ytr))
        p = np.exp(model.predict(Xte))

    res[name] = {
        "RMSE": mean_squared_error(yte, p) ** 0.5,
        "MAE": mean_absolute_error(yte, p),
        "R2": r2_score(yte, p)
    }


# ------------------------------------------------------------------
# 7. Validación espacial: estaciones no observadas
# ------------------------------------------------------------------

sp = []

for f in range(NST // 2):
    hold = [2 * f, 2 * f + 1]
    keep = [i for i in range(NST) if i not in hold]

    Wk = idw(st[keep], st[keep], loo=True)
    Wh = idw(st[keep], st[hold])

    A, ya = dataset(tr, obs[:, keep], Wk, static_s[keep])
    B, _ = dataset(te, obs[:, keep], Wh, static_s[hold])

    yb = np.concatenate([obs[i + H][hold] for i in te])

    model = hgb().fit(A, np.log(ya))
    sp.append((yb, np.exp(model.predict(B))))


yb = np.concatenate([a for a, _ in sp])
pb = np.concatenate([b for _, b in sp])

res["Gradient Boosting (estaciones no vistas)"] = {
    "RMSE": mean_squared_error(yb, pb) ** 0.5,
    "MAE": mean_absolute_error(yb, pb),
    "R2": r2_score(yb, pb)
}


# ------------------------------------------------------------------
# 8. Almacenamiento de resultados
# ------------------------------------------------------------------

SIMULADO.mkdir(parents=True, exist_ok=True)

with open(METRICAS_JSON, "w") as f:
    json.dump(res, f, indent=2)

pd.DataFrame(
    obs,
    columns=[f"E{i + 1}" for i in range(NST)]
).join(met).to_csv(DATOS_SIMULADOS_CSV, index=False)
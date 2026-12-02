"""
Modelo predictivo de contaminación atmosférica (PM2.5) con simulación de variables.

Flujo:
 1) Simula un dominio urbano (topografía, emisiones) y meteorología horaria.
 2) Simula el campo de PM2.5 con un modelo de caja + advección-difusión (verdad sintética).
 3) "Mide" el campo en estaciones ruidosas y entrena un modelo ML a H horas (Gradient Boosting).
 4) Valida en tiempo (hold-out) y en espacio (leave-stations-out), y genera mapas/animación.
Ejecutar:  python modelo_pm25.py   (requiere numpy, pandas, scipy, scikit-learn, matplotlib)
"""
import json

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation, PillowWriter
from scipy.ndimage import gaussian_filter, shift
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.inspection import permutation_importance
from sklearn.linear_model import RidgeCV
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

rng = np.random.default_rng(42)
N, DX, DAYS, H, NST = 32, 2.0, 75, 6, 14      # grilla NxN, celda 2 km, 75 días, horizonte 6 h, 14 estaciones
T = 24 * DAYS

# ------------------------------------------------------------------ 1. Dominio
xs = (np.arange(N) + .5) * DX
X, Y = np.meshgrid(xs, xs); c0 = xs.mean(); r = np.hypot(X - c0, Y - c0)
elev = 520 + 380 * (r / r.max()) ** 2 + 3 * gaussian_filter(rng.normal(0, 60, (N, N)), 3)  # cuenca
en = (elev - elev.min()) / np.ptp(elev)
nrm = lambda a: a / a.max()
road = ((abs(Y - c0) < DX) | (abs(Y - X) < DX * 1.2)).astype(float)
e_traf = nrm(gaussian_filter(road, 1.0) * np.exp(-r / 30))
ind = np.zeros((N, N))
for i, j in [(8, 24), (24, 8), (26, 26)]: ind[i, j] = 1
e_ind = nrm(gaussian_filter(ind, 1.2))
e_res = nrm(np.exp(-(r / 18) ** 2) * (0.7 + 0.3 * nrm(gaussian_filter(rng.random((N, N)), 2))))

# ------------------------------------------------------------------ 2. Meteorología simulada
def ar1(n, phi):
    e = rng.normal(0, np.sqrt(1 - phi ** 2), n); x = np.zeros(n)
    for i in range(1, n): x[i] = phi * x[i - 1] + e[i]
    return x

t = np.arange(T); hr = t % 24
z = np.interp(t / 24, np.arange(DAYS), ar1(DAYS, .8))          # >0: estancamiento sinóptico
diur = np.sin(2 * np.pi * (hr - 9) / 24)
Tair = 9 - 2.5 * z + 5 * diur + rng.normal(0, .5, T)
ws = np.clip(2.2 * np.exp(-.35 * z) * (.7 + .5 * diur) + rng.normal(0, .2, T), .3, None)
blh = np.clip((120 + 700 * np.clip(np.sin(np.pi * (hr - 7) / 10), 0, None)) * np.exp(-.3 * z), 80, None)
wdir = np.deg2rad(225 + 40 * ar1(T, .98))
u, v = -ws * np.sin(wdir), -ws * np.cos(wdir)
rain = np.convolve(rng.random(T) < .012, np.ones(6), "same") > 0
precip = rain * rng.gamma(2, .8, T)
RH = np.clip(68 - 1.5 * (Tair - 9) + 8 * rng.normal(size=T) * .5 + 15 * rain, 20, 100)
met = pd.DataFrame({"T": Tair, "RH": RH, "ws": ws, "u": u, "v": v, "blh": blh, "precip": precip,
                        "hsin": np.sin(2 * np.pi * hr / 24), "hcos": np.cos(2 * np.pi * hr / 24),
                        "weekend": ((t // 24) % 7 >= 5).astype(float)})

# ------------------------------------------------------------------ 3. Campo "verdad" de PM2.5
traf = .4 + np.exp(-((hr - 8) / 1.5) ** 2) + 1.1 * np.exp(-((hr - 19) / 2) ** 2)
traf = traf * np.where(met.weekend > 0, .7, 1)
heat = (.3 + 1.2 * np.exp(-((hr - 20) / 2.5) ** 2) + .6 * np.exp(-((hr - 7) / 2) ** 2)) * np.clip((14 - Tair) / 8, .1, 2)
BG = 10.0; C = np.full((N, N), 15.0); fields = np.empty((T, N, N), np.float32)
for k in range(T):
    E = 1.6 * traf[k] * e_traf + 1.6 * heat[k] * e_res + 2.0 * e_ind
    trap = 1 + .8 * (1 - en) * (blh[k] < 250)                    # atrapamiento topográfico nocturno
    C = shift(C, (0.4 * v[k] * 3.6 / DX * -1, 0.4 * u[k] * 3.6 / DX), order=1, mode="nearest")
    C = gaussian_filter(C, .6)
    C = C * np.exp(-(.01 + .15 * precip[k])) + BG * .03
    C = C + E * trap * (500 / blh[k]) / (.5 + ws[k] / 2)
    C = np.clip(C, 1, None); fields[k] = C

# ------------------------------------------------------------------ 4. Estaciones y características
st = []
while len(st) < NST:
    c = rng.uniform(4, 60, 2)
    if all(np.hypot(*(c - s)) > 9 for s in st): st.append(c)
si = np.clip((np.array(st) / DX).astype(int), 0, N - 1)          # (col, fila)
st = (si + .5) * DX
obs = fields[:, si[:, 1], si[:, 0]] * rng.lognormal(0, .08, (T, NST))
G = np.c_[X.ravel(), Y.ravel()]
static_g = np.c_[elev.ravel(), e_traf.ravel(), e_ind.ravel(), e_res.ravel()]
static_s = static_g[si[:, 1] * N + si[:, 0]]
mcols = list(met.columns)
cols = mcols + ["pm_idw_t", "pm_idw_t-6", "pm_idw_t-24", "elev", "e_traf", "e_ind", "e_res"]

def idw(src, dst, p=2, loo=False):
    d = np.linalg.norm(dst[:, None] - src[None], axis=2); w = 1 / np.maximum(d, .5) ** p
    if loo: np.fill_diagonal(w, 0)
    return w / w.sum(1, keepdims=True)

def feats(ti, W, static, ob):
    m = np.tile(met.iloc[ti][mcols].values.astype(float), (len(static), 1))
    return np.c_[m, W @ ob[ti], W @ ob[ti - 6], W @ ob[ti - 24], static]

def dataset(ts, ob, W, static):
    Xf = np.vstack([feats(i, W, static, ob) for i in ts])
    y = np.concatenate([ob[i + H] for i in ts]); return Xf, y

ts_all = np.arange(24, T - H); split = int(.75 * len(ts_all)); tr, te = ts_all[:split], ts_all[split:]
Wss = idw(st, st, loo=True); Wgs = idw(st, G)
Xtr, ytr = dataset(tr, obs, Wss, static_s); Xte, yte = dataset(te, obs, Wss, static_s)

def hgb(): return HistGradientBoostingRegressor(max_iter=400, learning_rate=.05, max_leaf_nodes=15, random_state=0)
models = {"Persistencia (IDW t)": None,
          "Ridge": make_pipeline(StandardScaler(), RidgeCV(np.logspace(-2, 3, 10))),
          "Gradient Boosting": hgb()}
res, preds = {}, {}
for n, m in models.items():
    if m is None: p = Xte[:, cols.index("pm_idw_t")]
    else:
        m.fit(Xtr, np.log(ytr)); p = np.exp(m.predict(Xte))
    preds[n] = p
    res[n] = {"RMSE": mean_squared_error(yte, p) ** .5, "MAE": mean_absolute_error(yte, p), "R2": r2_score(yte, p)}
print(pd.DataFrame(res).T.round(3))

# Validación espacial: se retienen 2 estaciones por pliegue (el IDW se recalcula sin ellas)
sp = []
for f in range(NST // 2):
    hold = [2 * f, 2 * f + 1]; keep = [i for i in range(NST) if i not in hold]
    Wk = idw(st[keep], st[keep], loo=True); Wh = idw(st[keep], st[hold])
    A, ya = dataset(tr, obs[:, keep], Wk, static_s[keep]); B, yb = dataset(te, obs[:, keep], Wh, static_s[hold])
    # el objetivo de las estaciones retenidas
    yb = np.concatenate([obs[i + H][hold] for i in te])
    m = hgb().fit(A, np.log(ya)); sp.append((yb, np.exp(m.predict(B))))
yb = np.concatenate([a for a, _ in sp]); pb = np.concatenate([b for _, b in sp])
res["Gradient Boosting (estaciones no vistas)"] = {"RMSE": mean_squared_error(yb, pb) ** .5,
                                                       "MAE": mean_absolute_error(yb, pb), "R2": r2_score(yb, pb)}
print("Validación espacial:", {k: round(v, 3) for k, v in res["Gradient Boosting (estaciones no vistas)"].items()})
json.dump(res, open("metricas.json", "w"), indent=2)  # noqa: SIM115
pd.DataFrame(obs, columns=[f"E{i+1}" for i in range(NST)]).join(met).to_csv("data/datos_simulados.csv", index=False)

best = models["Gradient Boosting"]
pi = permutation_importance(best, Xte[::5], np.log(yte[::5]), n_repeats=3, random_state=0)
imp = pd.Series(pi.importances_mean, index=cols).sort_values()
imp.to_csv("data/importancia_variables.csv", header=["importancia"])
print("N train, test:", len(ytr), len(yte))

# ------------------------------------------------------------------ 5. Visualización
def predict_map(ti):
    return np.exp(best.predict(feats(ti, Wgs, static_g, obs))).reshape(N, N)

# Fig 1: dominio
fig, ax = plt.subplots(1, 4, figsize=(17, 4))
for a, d, ttl, cm in zip(ax, [elev, e_traf, e_res, e_ind], ["Elevación (m)", "Emisión tráfico", "Emisión residencial (leña)", "Emisión industrial"],
                         ["terrain", "Reds", "Oranges", "Purples"]):
    im = a.imshow(d, origin="lower", extent=[0, N * DX] * 2, cmap=cm); a.set_title(ttl); plt.colorbar(im, ax=a, shrink=.8)
    a.scatter(*st.T, c="k", marker="^", s=30)
ax[0].set_xlabel("km (triángulos = estaciones)"); plt.tight_layout(); plt.savefig("assets/figs/fig1_dominio.png", dpi=130); plt.close()

# Fig 2: meteorología y PM2.5 simulados (primeros 10 días)
s = slice(0, 240); fig, ax = plt.subplots(4, 1, figsize=(12, 8), sharex=True)
ax[0].plot(met["T"][s]); ax[0].set_ylabel("T (°C)"); ax[1].plot(blh[s], c="g"); ax[1].set_ylabel("CLP (m)")
ax[2].plot(ws[s], c="b"); ax[2].set_ylabel("Viento (m/s)"); ax[3].plot(obs[s]); ax[3].set_ylabel("PM2.5 (µg/m³)")
ax[3].set_xlabel("hora"); plt.tight_layout(); plt.savefig("assets/figs/fig2_variables_simuladas.png", dpi=130); plt.close()

# Fig 3: desempeño
fig, ax = plt.subplots(1, 3, figsize=(17, 4.8))
p = preds["Gradient Boosting"]; ax[0].hexbin(yte, p, gridsize=40, bins="log", cmap="viridis")
lim = [0, max(yte.max(), p.max())]; ax[0].plot(lim, lim, "r--"); ax[0].set_xlabel("Observado"); ax[0].set_ylabel("Predicho")
ax[0].set_title(f"Test temporal (t+{H} h)  R²={res['Gradient Boosting']['R2']:.2f}")
n_te = len(te); j = 0; ax[1].plot(yte.reshape(n_te, NST)[:240, j], label="Observado"); ax[1].plot(p.reshape(n_te, NST)[:240, j], label="Predicho")
ax[1].legend(); ax[1].set_title("Serie en estación E1 (10 días de test)"); ax[1].set_xlabel("hora")
imp.tail(12).plot.barh(ax=ax[2]); ax[2].set_title("Importancia por permutación"); plt.tight_layout()
plt.savefig("assets/figs/fig3_desempeno.png", dpi=130); plt.close()

# Fig 4: mapa verdad vs predicción en el peor episodio del test
tt = te[np.argmax([fields[i + H].mean() for i in te])]
tr_, pr_ = fields[tt + H], predict_map(tt); vm = max(tr_.max(), pr_.max())
fig, ax = plt.subplots(1, 3, figsize=(16, 4.6))
for a, d, ttl, cm, kw in [(ax[0], tr_, "PM2.5 real simulado", "inferno", {"vmin": 0, "vmax": vm}),
                          (ax[1], pr_, f"PM2.5 predicho (t+{H} h)", "inferno", {"vmin": 0, "vmax": vm}),
                          (ax[2], pr_ - tr_, "Error (pred − real)", "RdBu_r", {"vmin": -vm / 3, "vmax": vm / 3})]:
    im = a.imshow(d, origin="lower", extent=[0, N * DX] * 2, cmap=cm, **kw); a.set_title(ttl); plt.colorbar(im, ax=a, shrink=.8)
    a.scatter(*st.T, c="w", edgecolors="k", marker="^", s=40)
plt.tight_layout(); plt.savefig("assets/figs/fig4_mapa_episodio.png", dpi=130); plt.close()

# Animación GIF (48 h del periodo de test)
frames = te[:48]; fig, ax = plt.subplots(1, 2, figsize=(10, 4.4)); vmx = 150
ims = [a.imshow(np.zeros((N, N)), origin="lower", extent=[0, N * DX] * 2, cmap="inferno", vmin=0, vmax=vmx) for a in ax]
plt.colorbar(ims[1], ax=ax, shrink=.8, label="µg/m³"); tx = fig.suptitle("")
def upd(k):
    i = frames[k]; ims[0].set_data(fields[i + H]); ims[1].set_data(predict_map(i))
    ax[0].set_title("Real simulado"); ax[1].set_title("Predicción ML"); tx.set_text(f"Hora objetivo: día {(i + H) // 24}, {(i + H) % 24:02d}:00")
    return ims
FuncAnimation(fig, upd, frames=len(frames)).save("assets/figs/animacion_pm25.gif", writer=PillowWriter(fps=4)); plt.close()
print("Listo. Figuras y GIF generados.")
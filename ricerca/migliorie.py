"""Ricerca del 30/12/2026: ogni leva del bot provata su dati veri. SOLO backtest, main non viene toccato.

CRITERI SCRITTI PRIMA DI VEDERE I RISULTATI
Base = sistema attuale. Ogni variante cambia UNA leva. Per non confondere bravura e fortuna del giorno di
ribilanciamento, base e varianti si misurano come media di più giorni di partenza (0, 5, 10, 15 del mese).
Una variante è PROMOSSA solo se:
  1. Sharpe più alto della base dal 2006, dal 2015, dal 2021 e negli ultimi 3 anni (regola di governance);
  2. drawdown massimo mai peggiore di oltre 1 punto negli stessi periodi (regola di governance);
  3. rispetta i limiti fissi: niente leva, massimo 20% per posizione, costi pieni (0,15% per lato);
  4. il vantaggio di Sharpe sull'intera storia regge a un test di ricampionamento a blocchi corretto per il
     numero di varianti provate (Reality Check): p < 0,10. Provando decine di varianti qualcuna vince per caso.
Se passa 1-3 ma non 4 è solo un INDIZIO: non si adotta.

Convenzioni: decisione sulla chiusura di t, esecuzione all'apertura di t+1; quote che derivano tra un
ribilanciamento e l'altro; liquidità al tasso dei T-bill (^IRX); prezzi rettificati per i dividendi.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bot import data as dmod  # noqa: E402
from bot.config import load_config  # noqa: E402

UNI = ["SPY", "QQQ", "IWM", "EFA", "EEM", "TLT", "IEF", "GLD", "DBC", "VNQ"]
AZ_USA = ["SPY", "QQQ", "IWM"]
COSTO = 0.0015
PERIODI = {"dal_2006": "2006-02-01", "dal_2015": "2015-01-01", "dal_2021": "2021-01-01", "ultimi_3_anni": "2023-12-01"}
BASE = dict(sma=200, lbs=(21, 63, 126, 252), filtro="zero", top_n=5, peso="inv", vol_lb=63, cap=0.20, band=0.02,
            skip=0, sched="mese", passo=1, offs=(0, 5, 10, 15), tranche=1)


class Dati:
    def __init__(self, d: dict, rf: pd.Series, vix: pd.Series | None):
        idx = pd.DatetimeIndex(sorted(set().union(*[df.index for df in d.values()])))
        self.idx, self.uni = idx, list(d)
        g = lambda c: pd.DataFrame({t: d[t][c] for t in d}).reindex(idx).ffill()
        self.C, self.O, self.H, self.L = g("Close"), g("Open"), g("High"), g("Low")
        self.rf = rf.reindex(idx, method="ffill").fillna(0.015)
        self.vix = vix.reindex(idx, method="ffill") if vix is not None else None
        c, o = self.C.to_numpy(), self.O.to_numpy()
        self.gap = np.nan_to_num(o[1:] / c[:-1], nan=1.0)
        self.gap = np.vstack([np.ones(c.shape[1]), self.gap])
        self.oc = np.nan_to_num(c / o, nan=1.0)
        self.giorni = np.r_[0, np.diff(idx.values).astype("timedelta64[D]").astype(int)]
        per = idx.to_period("M")
        self.k_mese = pd.Series(1, index=idx).groupby(per).cumsum().to_numpy() - 1
        self.mese = np.array([p.year * 12 + p.month for p in per])
        self.memo: dict = {}

    def cache(self, key, f):
        if key not in self.memo:
            self.memo[key] = f()
        return self.memo[key]


def segnali(D: Dati, p: dict):
    C = D.C
    sma = D.cache(("sma", p["sma"]), lambda: C.rolling(p["sma"]).mean()) if p["sma"] else None
    sk = p["skip"]
    score = D.cache(("sc", p["lbs"], sk), lambda: sum(C.shift(sk) / C.shift(n) - 1 for n in p["lbs"]) / len(p["lbs"]))
    vol = D.cache(("vol", p["vol_lb"]), lambda: C.pct_change().rolling(p["vol_lb"]).std() * np.sqrt(252))
    ok = score.notna() & vol.gt(0)
    if sma is not None:
        ok &= C > sma
    if p["filtro"] == "zero":
        ok &= score > 0
    elif p["filtro"] == "cash":  # deve battere i T-bill sugli stessi orizzonti
        r = sum((1 + D.rf / 252).rolling(n).apply(np.prod, raw=True) - 1 for n in p["lbs"]) / len(p["lbs"])
        ok &= score.gt(r, axis=0)
    rank = score / vol if p.get("rank") == "rischio" else score
    return ok.to_numpy(), rank.to_numpy(), vol.to_numpy(), score.to_numpy()


def pesi(D, p, i, ok, rank, vol, score, tenuti):
    """Pesi obiettivo alla chiusura del giorno i, stesse regole di bot/strategy.py + bot/engine.py."""
    n, w = len(D.uni), np.zeros(len(D.uni))
    if p.get("canarino"):  # emergenti e obbligazioni medie: se uno dei due scende si dimezza, se tutti e due si esce
        coppia = p["canarino"] if isinstance(p["canarino"], tuple) else ("EEM", "IEF")
        giu = sum(score[i, D.uni.index(t)] <= 0 for t in coppia)
        if giu == 2:
            return w
    cand = [j for j in np.argsort(-np.nan_to_num(rank[i], nan=-9e9), kind="stable") if ok[i, j]]
    if p.get("max_usa"):
        usa = [j for j in cand if D.uni[j] in AZ_USA]
        cand = [j for j in cand if j not in usa[p["max_usa"]:]]
    if p.get("isteresi"):  # chi è già dentro resta finché è nei primi top_n + isteresi
        larghi = cand[: p["top_n"] + p["isteresi"]]
        dentro = [j for j in larghi if tenuti[j]]
        cand = (dentro + [j for j in cand if j not in dentro])[: p["top_n"]]
    cand = cand[: p["top_n"]]
    if not cand:
        return w
    slot = 1 / p["top_n"]
    if p["peso"] == "inv":
        inv = 1 / vol[i, cand]
        w[cand] = slot * len(cand) * inv / inv.sum()
    elif p["peso"] == "score":
        s = np.maximum(score[i, cand], 1e-6)
        w[cand] = slot * len(cand) * s / s.sum()
    else:
        w[cand] = slot
    w = np.minimum(w, p["cap"])
    if p.get("riempi_ief") and ok[i, D.uni.index("IEF")]:
        j = D.uni.index("IEF")
        w[j] = min(p["cap"], w[j] + 1 - w.sum())
    if p.get("canarino") and giu == 1:
        w *= 0.5
    if p.get("vol_target"):
        R = D.cache("ret", lambda: D.C.pct_change().fillna(0).to_numpy())
        rv = (R[max(0, i - 62): i + 1] @ w).std() * np.sqrt(252)
        if rv > p["vol_target"]:
            w *= p["vol_target"] / rv
    if p.get("vix_max") and D.vix is not None and D.vix.iloc[i] > p["vix_max"]:
        w *= 0.5
    return w


def giorni_decisione(D, p, off):
    if p["sched"] == "mese":
        return (D.k_mese == off) & (D.mese % p["passo"] == (off // 5) % p["passo"] if p["passo"] > 1 else True)
    return (np.arange(len(D.idx)) % p["passo"]) == off


def simula(D: Dati, p: dict, off: int):
    ok, rank, vol, score = segnali(D, p)
    T, n = len(D.idx), len(D.uni)
    if p["tranche"] > 1:
        offs = [off + 5 * k for k in range(p["tranche"])] if p["tranche"] == 4 else [off, off + 10]
        dec = {o: giorni_decisione(D, p, o) for o in offs}
        quote = {o: np.zeros(n) for o in offs}
    else:
        dec = {off: giorni_decisione(D, p, off)}
    band = p["band"] / p["tranche"]
    hold, cash, pend = np.zeros(n), 1.0, None
    eq, turn, esp = np.empty(T), 0.0, np.zeros(T)
    C, smaX = D.C.to_numpy(), (D.C.rolling(200).mean().to_numpy() if p.get("esci_sma") else None)
    picco, eq_picco_mese, rf, L, O = np.zeros(n), 1.0, D.rf.to_numpy(), D.L.to_numpy(), D.O.to_numpy()
    for i in range(T):
        hold = hold * D.gap[i]
        if p.get("esec") == "chiusura":
            hold = hold * D.oc[i]
        if pend is not None:
            tot = cash + hold.sum()
            tgt = np.where(np.isnan(pend), hold, np.nan_to_num(pend) * tot * (1 - 2 * COSTO))
            delta = tgt - hold
            intero = (hold < 1e-12) | (tgt < 1e-12)
            delta[(~intero) & (np.abs(delta) < band * tot)] = 0
            c = COSTO * np.abs(delta).sum()
            nuovi = (hold < 1e-12) & (delta > 0)
            hold = hold + delta
            cash -= delta.sum() + c
            turn += np.abs(delta).sum() / tot
            picco[nuovi] = (C if p.get("esec") == "chiusura" else O)[i][nuovi]
            pend = None
        if p.get("esec") != "chiusura":
            hold = hold * D.oc[i]
        cash *= 1 + rf[i] * D.giorni[i] / 365
        e = cash + hold.sum()
        eq[i], esp[i] = e, hold.sum() / e
        vivi = hold > 1e-12
        picco = np.where(vivi, np.maximum(picco, np.nan_to_num(C[i])), 0)
        # ---- decisioni alla chiusura
        nuovo = False
        for o, giorno in dec.items():
            if giorno[i]:
                w = pesi(D, p, i, ok, rank, vol, score, vivi)
                if p["tranche"] > 1:
                    quote[o] = w
                    w = sum(quote.values()) / p["tranche"]
                pend, nuovo, eq_picco_mese = w.copy(), True, e
        if nuovo:
            continue
        esci = np.zeros(n, bool)
        if p.get("esci_sma"):
            esci |= vivi & (C[i] < smaX[i] * (1 - p["esci_sma_margine"]))
        if p.get("stop_mobile"):
            esci |= vivi & (C[i] < picco * (1 - p["stop_mobile"]))
        if p.get("stop_atr"):
            a = D.cache("vol20", lambda: (D.C.pct_change().rolling(20).std()).to_numpy())
            esci |= vivi & (C[i] < picco * (1 - p["stop_atr"] * np.nan_to_num(a[i], nan=1)))
        if esci.any():
            pend = np.full(n, np.nan)
            pend[esci] = 0.0
        if p.get("crash"):
            eq_picco_mese = max(eq_picco_mese, e)
            if e < eq_picco_mese * (1 - p["crash"]) and vivi.any():
                pend = np.where(vivi, hold / e * 0.5, np.nan)
                eq_picco_mese = e
        if p.get("vix_uscita") and D.vix is not None and D.vix.iloc[i] > p["vix_uscita"] and D.vix.iloc[i - 1] <= p["vix_uscita"] and vivi.any():
            pend = np.where(vivi, hold / e * 0.5, np.nan)
    s = pd.Series(eq, index=D.idx)
    anni = (D.idx[-1] - pd.Timestamp("2006-02-01")).days / 365.25
    return s, turn / anni, float(pd.Series(esp, index=D.idx).loc["2006-02-01":].mean())


def met(r: pd.Series) -> dict:
    eq = (1 + r).cumprod()
    a = len(r) / 252
    return {"CAGR": round(100 * (eq.iloc[-1] ** (1 / a) - 1), 2), "vol": round(100 * r.std() * 252 ** .5, 2),
            "sharpe": round(r.mean() / r.std() * 252 ** .5, 3), "dd": round(100 * (eq / eq.cummax() - 1).min(), 2)}


VAR = {
    # 1. quando si ribilancia
    "tranche_4_settimanali": dict(tranche=4, offs=(0,)), "tranche_2_quindicinali": dict(tranche=2, offs=(0, 5)),
    "ogni_settimana": dict(sched="giorni", passo=5, offs=(0, 1, 2, 3, 4)),
    "ogni_2_settimane": dict(sched="giorni", passo=10, offs=(0, 2, 5, 7)),
    "ogni_2_mesi": dict(passo=2), "ogni_3_mesi": dict(passo=3, offs=(0, 5, 10)),
    # 2. filtro di trend
    "media_100": dict(sma=100), "media_150": dict(sma=150), "media_250": dict(sma=250), "senza_media": dict(sma=None),
    # 3. momentum
    "mom_12": dict(lbs=(252,)), "mom_6": dict(lbs=(126,)), "mom_3": dict(lbs=(63,)), "mom_3_6_12": dict(lbs=(63, 126, 252)),
    "mom_6_12": dict(lbs=(126, 252)), "mom_1_3_6": dict(lbs=(21, 63, 126)), "mom_12_salta_1": dict(lbs=(252,), skip=21),
    "mom_su_rischio": dict(rank="rischio"), "deve_battere_tbill": dict(filtro="cash"),
    # 4. pesi (il tetto del 20% è un limite fisso)
    "vol_21": dict(vol_lb=21), "vol_126": dict(vol_lb=126), "vol_252": dict(vol_lb=252), "pesi_uguali": dict(peso="ug"),
    "pesi_momentum": dict(peso="score"),
    # 5. numero di ETF e doppioni
    "top_3": dict(top_n=3), "top_4": dict(top_n=4), "top_6": dict(top_n=6), "max_1_usa": dict(max_usa=1), "max_2_usa": dict(max_usa=2),
    # 6. costi e rotazione
    "banda_0": dict(band=0.0), "banda_1": dict(band=0.01), "banda_4": dict(band=0.04), "isteresi_1": dict(isteresi=1), "isteresi_2": dict(isteresi=2),
    "esecuzione_in_chiusura": dict(esec="chiusura"),
    # 7. protezione dentro il mese
    "esci_sotto_media200": dict(esci_sma=True, esci_sma_margine=0.0), "esci_sotto_media200_-2%": dict(esci_sma=True, esci_sma_margine=0.02),
    "stop_mobile_5": dict(stop_mobile=0.05), "stop_mobile_8": dict(stop_mobile=0.08), "stop_mobile_10": dict(stop_mobile=0.10),
    "stop_mobile_15": dict(stop_mobile=0.15), "stop_vol_5": dict(stop_atr=5), "stop_vol_8": dict(stop_atr=8),
    "crollo_-3": dict(crash=0.03), "crollo_-5": dict(crash=0.05),
    "vix_30_dimezza": dict(vix_uscita=30), "vix_25_al_ribilanciamento": dict(vix_max=25), "vix_30_al_ribilanciamento": dict(vix_max=30),
    # 8. rischio di portafoglio e liquidità
    "vol_target_8": dict(vol_target=0.08), "vol_target_10": dict(vol_target=0.10), "vol_target_12": dict(vol_target=0.12),
    "canarino": dict(canarino=True), "liquidita_in_IEF": dict(riempi_ief=True),
}
for t in UNI:
    VAR[f"senza_{t}"] = dict(escludi=t)
SOLO_INFO = {"pesi_uguali", "top_3", "top_4", "top_6"}  # già provate a novembre: qui solo come controllo


def media_offset(D, p):
    rr, tt, ee, dds = [], [], [], []
    for off in p["offs"]:
        s, t, e = simula(D, p, off)
        r = s.pct_change().loc[PERIODI["dal_2006"]:]
        rr.append(r); tt.append(t); ee.append(e)
        dds.append(met(r)["dd"])
    return pd.concat(rr, axis=1).mean(axis=1), np.mean(tt), np.mean(ee), dds


def reality_check(R: pd.DataFrame, base: str, B=3000, blocco=21, seme=7):
    """p-value corretto per il numero di varianti (White 2000, ricampionamento stazionario a blocchi) sulla differenza di Sharpe."""
    X = R.to_numpy(); T, k = X.shape
    b = R.columns.get_loc(base)
    sh = lambda Y: Y.mean(0) / Y.std(0) * 252 ** .5
    oss = sh(X) - sh(X)[b]
    rng = np.random.default_rng(seme)
    boot = np.empty((B, k))
    for q in range(B):
        nuovi = rng.random(T) < 1 / blocco
        nuovi[0] = True
        start = rng.integers(0, T, T)
        ult = np.maximum.accumulate(np.where(nuovi, np.arange(T), 0))
        ix = (start[ult] + np.arange(T) - ult) % T
        s = sh(X[ix])
        boot[q] = s - s[b] - oss
    mx = boot.max(1)
    return {c: {"diff_sharpe": round(float(oss[j]), 3), "p_singolo": round(float((boot[:, j] >= oss[j]).mean()), 3),
                "p_corretto": round(float((mx >= oss[j]).mean()), 3)} for j, c in enumerate(R.columns) if j != b}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="ricerca/risultati")
    ap.add_argument("--sintetico", action="store_true")
    ap.add_argument("--bot-equity")
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    cfg = load_config("config.json")
    vix = None
    info = {}
    if a.sintetico:
        d = dmod.synthetic(UNI, start="2005-01-01", end="2026-12-29")
        rf = pd.Series(0.02, index=d["SPY"].index)
        vix = pd.Series(18 + 8 * np.random.default_rng(1).standard_normal(len(rf)), index=rf.index)
    else:
        import yfinance as yf
        d = dmod.load_yfinance(UNI, "2005-01-01")
        rf = dmod.load_cash_rate(cfg)
        v = yf.Ticker("^VIX").history(start="2005-01-01")["Close"]
        v.index = pd.to_datetime(v.index).tz_localize(None).normalize()
        vix = v[~v.index.duplicated(keep="last")]
        divs, splits = {}, {}
        for t in UNI:
            divs[t], splits[t] = dmod.corporate_actions(yf.Ticker(t).history(start="2005-01-01", auto_adjust=False, actions=True))
        info["dividendi_yahoo_per_anno"] = {t: pd.Series({k: 1 for k in divs[t]}).groupby(lambda x: x[:4]).sum().to_dict() if divs[t] else {} for t in UNI}
        info["dividendi_DBC"] = divs["DBC"]
        info["split"] = splits
        # anteprima del ribilanciamento, con e senza il dividendo DBC mancante
        senza = dict(d)
        miss = dmod.missing_dividends(dmod.manual_dividends().get("DBC", {}), divs["DBC"])
        x = d["DBC"].copy()
        for g, per in miss.items():
            prima = x.index < pd.Timestamp(g)
            prev = float(x.loc[prima, "Close"].iloc[-1])
            x.loc[prima, ["Open", "High", "Low", "Close"]] *= (prev + per) / prev
        senza["DBC"] = x
        for nome, dd in (("corretto", d), ("come_yahoo", senza)):
            D0 = Dati(dd, rf, vix)
            ok, rank, vol, sc = segnali(D0, BASE)
            w = pesi(D0, BASE, len(D0.idx) - 1, ok, rank, vol, sc, np.zeros(len(UNI), bool))
            info[f"anteprima_{nome}"] = {"data": str(D0.idx[-1].date()), "etf": {t: {"chiusura": round(float(D0.C[t].iloc[-1]), 2),
                "media200": round(float(D0.C[t].rolling(200).mean().iloc[-1]), 2), "momentum_%": round(100 * float(sc[-1, j]), 2),
                "ammesso": bool(ok[-1, j]), "peso_%": round(100 * float(w[j]), 1)} for j, t in enumerate(UNI)}}
    (out / "info.json").write_text(json.dumps(info, indent=1, ensure_ascii=False))
    D = Dati(d, rf, vix)
    R, tab = {}, {}

    def prova(nome, mod):
        mod = dict(mod)
        DD = D
        if (x := mod.pop("escludi", None)):
            DD = Dati({t: v for t, v in d.items() if t != x}, rf, vix)
        r, turn, esp, dds = media_offset(DD, {**BASE, **mod})
        R[nome] = r
        tab[nome] = {"rotazione_annua": round(turn, 2), "esposizione_%": round(100 * esp, 1), "dd_singoli_giorni": dds,
                     **{k: met(r.loc[v:]) for k, v in PERIODI.items()}}
        print(nome, tab[nome]["dal_2006"], flush=True)

    prova("BASE", {})
    # fortuna del giorno: la stessa identica regola, partendo da ognuno dei 19 giorni di borsa del mese
    giorno = {}
    for k in range(19):
        s, _, _ = simula(D, BASE, k)
        r = s.pct_change().loc[PERIODI["dal_2006"]:]
        giorno[k] = {n: met(r.loc[v:]) for n, v in PERIODI.items()}
        if k == 0:
            r0 = r
    for n, m in VAR.items():
        prova(n, m)
    if a.bot_equity and Path(a.bot_equity).exists():
        eb = pd.read_csv(a.bot_equity, index_col=0, parse_dates=True)["strategia"].pct_change().dropna()
        j = eb.index.intersection(r0.index)
        info["controllo_simulatore"] = {"correlazione_col_motore_vero": round(float(eb[j].corr(r0[j])), 4), "motore_vero": met(eb[j]), "simulatore": met(r0[j])}
    bh = D.C.pct_change().loc[PERIODI["dal_2006"]:]
    rif = {"SPY": bh["SPY"].fillna(0), "10_ETF_pesi_uguali": bh.mean(axis=1).fillna(0)}
    for q in (0.25, 0.5):
        rif[f"bot_{int(100 - 100 * q)}_+_SPY_{int(100 * q)}"] = (1 - q) * R["BASE"] + q * rif["SPY"]
    riferimenti = {n: {k: met(r.loc[v:]) for k, v in PERIODI.items()} for n, r in rif.items()}
    M = pd.DataFrame(R).dropna()
    rc = reality_check(M, "BASE")
    b = tab["BASE"]
    for n in VAR:
        x = tab[n]
        gov = all(x[k]["sharpe"] > b[k]["sharpe"] and x[k]["dd"] >= b[k]["dd"] - 1 for k in PERIODI)
        tab[n] |= rc[n] | {"supera_governance": gov, "esito": "PROMOSSA" if gov and rc[n]["p_corretto"] < 0.10 else "indizio" if gov else "bocciata"}
    json.dump({"base": b, "varianti": {n: tab[n] for n in VAR}, "giorno_di_partenza": giorno, "riferimenti": riferimenti,
               "n_varianti": len(VAR)}, open(out / "rotazione.json", "w"), indent=1)
    (out / "info.json").write_text(json.dumps(info, indent=1, ensure_ascii=False))
    M.astype("float32").to_csv(out / "rendimenti_varianti.csv.gz", float_format="%.6f")


if __name__ == "__main__":
    main()

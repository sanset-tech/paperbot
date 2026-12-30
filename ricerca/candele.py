"""Candele del Laboratorio su 20 anni invece che su 27 giorni. SOLO backtest, nessuna regola viene cambiata.

Stesse definizioni di lab_data.py (controllate riga per riga su un campione), stessi 18 ETF, stessa misura:
segnale sulla candela chiusa di t, entrata all'apertura di t+1, uscita in chiusura, costo 0,10%.
In più: uscita dopo 3, 5, 10 giorni e stop a -1,5% come nelle operazioni vere.

CRITERI SCRITTI PRIMA DI VEDERE I RISULTATI (quelli di regole/correnti, più due contro i falsi positivi)
Un pattern (da solo o con un filtro) FUNZIONA solo se: almeno 30 casi su 15 giorni; media netta > +0,10%; giusti > 55%;
eccesso su SPY > 0; media netta > 0 sia nel 2006-2015 sia dal 2016; p della media netta < 0,05 / numero di prove (Bonferroni),
con errori raggruppati per giorno perché 18 ETF nello stesso giorno non sono 18 prove indipendenti.

Limiti: le notizie non si possono ricostruire sul passato, quindi il metodo "notizia + candela" si prova solo per la parte
candela. Il future S&P delle 8:30 è sostituito dal gap di apertura di SPY.
"""
import argparse
import json
import sys
from math import erf, sqrt
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import lab_data  # noqa: E402
from bot import data as dmod  # noqa: E402

COSTO, STOP = 0.10, 1.5
DIR = {"hammer": 1, "shooting star": -1, "engulfing rialzista": 1, "engulfing ribassista": -1, "morning star": 1,
       "evening star": -1, "three white soldiers": 1, "three black crows": -1}


def pattern_vettoriali(d: pd.DataFrame) -> dict:
    o, h, l, c = d["Open"], d["High"], d["Low"], d["Close"]
    up = c > c.rolling(20).mean()
    body, rng = (c - o).abs(), h - l
    top, bot = np.maximum(o, c), np.minimum(o, c)
    upper, lower = h - top, bot - l
    avg = body.rolling(10).mean().shift(1)
    bull, bear = c > o, c < o
    s = lambda x, k=1: x.shift(k)
    b1, b2 = bull.shift(1, fill_value=False), bull.shift(2, fill_value=False)
    r1, r2 = bear.shift(1, fill_value=False), bear.shift(2, fill_value=False)
    P = {
        "doji": (rng > 0) & (body <= 0.1 * rng),
        "hammer": (body > 0) & (lower >= 2 * body) & (upper <= body) & ~up,
        "shooting star": (body > 0) & (upper >= 2 * body) & (lower <= body) & up,
        "engulfing rialzista": r1 & bull & (o <= s(c)) & (c >= s(o)) & (body > s(body)),
        "engulfing ribassista": b1 & bear & (o >= s(c)) & (c <= s(o)) & (body > s(body)),
        "morning star": r2 & (s(body, 2) > avg) & (s(body) < 0.3 * s(body, 2)) & bull & (c > (s(o, 2) + s(c, 2)) / 2),
        "evening star": b2 & (s(body, 2) > avg) & (s(body) < 0.3 * s(body, 2)) & bear & (c < (s(o, 2) + s(c, 2)) / 2),
        "three white soldiers": bull & b1 & b2 & (c > s(c)) & (s(c) > s(c, 2)) & (s(o, 2) < s(o)) & (s(o) <= s(c, 2)) & (s(o) < o) & (o <= s(c)),
        "three black crows": bear & r1 & r2 & (c < s(c)) & (s(c) < s(c, 2)) & (s(c, 2) <= s(o)) & (s(o) < s(o, 2)) & (s(c) <= o) & (o < s(o)),
        "inside bar": (h < s(h)) & (l > s(l)),
    }
    verso = np.where(up, 1, -1)
    return {k: (v.to_numpy() & (np.arange(len(d)) >= 24), np.full(len(d), DIR[k]) if k in DIR else verso) for k, v in P.items()}


def rsi2(c):
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=.5, adjust=False).mean(); dn = (-d.clip(upper=0)).ewm(alpha=.5, adjust=False).mean()
    return (100 - 100 / (1 + up / dn)).where(dn > 0, 100.0)


def riga(x: pd.DataFrame, col="netto") -> dict:
    n = len(x)
    if n < 30:
        return {"n": n}
    v = x[col].to_numpy(); m = v.mean()
    g = pd.Series(v - m).groupby(x["giorno"].to_numpy()).sum()
    se = sqrt((g ** 2).sum()) / n
    z = m / se if se else 0
    non_spy = x[x.ticker != "SPY"]
    a, b = x[x.giorno < "2016"], x[x.giorno >= "2016"]
    return {"n": n, "giorni": int(x.giorno.nunique()), "media_netta": round(m, 3), "ic90": [round(m - 1.645 * se, 3), round(m + 1.645 * se, 3)],
            "giusti_%": round(100 * (v > 0).mean(), 1), "eccesso_spy": round(non_spy["eccesso"].mean(), 3), "media_stop": round(x["stop"].mean(), 3),
            "2006_2015": round(a[col].mean(), 3) if len(a) else None, "dal_2016": round(b[col].mean(), 3) if len(b) else None,
            "p": round(1 - 0.5 * (1 + erf(z / sqrt(2))), 5), "dopo_3g": round(x["h3"].mean(), 3), "dopo_5g": round(x["h5"].mean(), 3),
            "dopo_10g": round(x["h10"].mean(), 3), "eccesso_5g": round(non_spy["e5"].mean(), 3)}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default="ricerca/risultati"); ap.add_argument("--sintetico", action="store_true")
    a = ap.parse_args(); out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    uni = lab_data.UNIVERSE
    if a.sintetico:
        d = dmod.synthetic(uni, start="2005-01-01", end="2026-12-29")
        vix = pd.Series(18.0, index=d["SPY"].index)
    else:
        import yfinance as yf
        d = dmod.load_yfinance(uni, "2005-01-01")
        vix = yf.Ticker("^VIX").history(start="2005-01-01")["Close"]
        vix.index = pd.to_datetime(vix.index).tz_localize(None).normalize()
        vix = vix[~vix.index.duplicated(keep="last")]
    # controllo: stesse risposte di lab_data.patterns
    rng, diversi, provati = np.random.default_rng(3), 0, 0
    for t in uni:
        pv = pattern_vettoriali(d[t])
        for i in rng.integers(60, len(d[t]), 60):
            vero = {(p["pattern"], 1 if p["direzione_attesa"] == "rialzo" else -1) for p in lab_data.patterns(d[t].iloc[i - 40: i + 1])}
            mio = {(k, int(s[i])) for k, (m, s) in pv.items() if m[i]}
            provati += 1; diversi += vero != mio
    spy = d["SPY"]
    spy_oc = 100 * (spy.Close / spy.Open - 1)
    spy_gap = 100 * (spy.Open / spy.Close.shift(1) - 1)
    ampiezza = pd.DataFrame({t: (x.Close > x.Close.rolling(50).mean()) for t, x in d.items()}).mean(axis=1) * 100
    righe, deriva = [], {}
    for t, x in d.items():
        x = x.loc["2005-06-01":]
        O1, C1, H1, L1 = (x[k].shift(-1) for k in ("Open", "Close", "High", "Low"))
        oc = 100 * (C1 / O1 - 1)
        g1 = pd.Series(x.index, index=x.index).shift(-1)
        notte = 100 * (x.Open / x.Close.shift(1) - 1)
        deriva[t] = {"notte_annuo_%": round(float(notte.loc["2006":].mean() * 252), 1), "giorno_annuo_%": round(float(100 * (x.Close / x.Open - 1).loc["2006":].mean() * 252), 1)}
        s1 = g1.map(spy_oc); gap1 = g1.map(spy_gap)
        so = spy.Open.reindex(x.index); sc = spy.Close.reindex(x.index)
        ctx = pd.DataFrame({"m50": x.Close > x.Close.rolling(50).mean(), "rsi2": rsi2(x.Close), "vol": x.Volume / x.Volume.rolling(20).mean().shift(1),
                            "vix": vix.reindex(x.index, method="ffill"), "amp": ampiezza.reindex(x.index), "gap": gap1})
        for nome, (m, s) in pattern_vettoriali(x).items():
            m = m & oc.notna().to_numpy()
            if not m.any():
                continue
            S = pd.Series(s, index=x.index)[m]; k = ctx[m]
            lordo = S * oc[m]
            contro = np.where(S > 0, 100 * (L1[m] / O1[m] - 1), -100 * (H1[m] / O1[m] - 1))
            r = {"ticker": t, "pattern": nome, "giorno": g1[m].dt.strftime("%Y-%m-%d"), "netto": lordo - COSTO, "eccesso": lordo - S * s1[m],
                 "stop": np.where(contro <= -STOP, -STOP, lordo) - COSTO,
                 "trend_concorde": (k.m50 == (S > 0)), "estremo_rsi2": np.where(S > 0, k.rsi2 < 10, k.rsi2 > 90), "volume_alto": k.vol >= 1.5,
                 "vix_alto": k.vix >= 20, "ampiezza_concorde": np.where(S > 0, k.amp >= 60, k.amp <= 40), "futures_concordi": S * k.gap > 0.20}
            for h in (3, 5, 10):
                rr = 100 * (x.Close.shift(-h) / O1 - 1)
                r[f"h{h}"] = S * rr[m] - COSTO
                if h == 5:
                    r["e5"] = S * (rr[m] - 100 * (sc.shift(-h) / so.shift(-1) - 1)[m])
            righe.append(pd.DataFrame(r))
    X = pd.concat(righe, ignore_index=True)
    X = X[X.giorno >= "2006"]
    filtri = ["trend_concorde", "estremo_rsi2", "volume_alto", "vix_alto", "ampiezza_concorde", "futures_concordi"]
    tab = {}
    for nome in list(dict.fromkeys(X.pattern)):
        y = X[X.pattern == nome]
        tab[nome] = riga(y)
        for f in filtri:
            tab[f"{nome} + {f}"] = riga(y[y[f]]); tab[f"{nome} + non {f}"] = riga(y[~y[f].astype(bool)])
    prove = sum("p" in v for v in tab.values())
    for v in tab.values():
        if "p" in v:
            v["funziona"] = bool(v["giorni"] >= 15 and v["media_netta"] > 0.10 and v["giusti_%"] > 55 and v["eccesso_spy"] > 0
                                 and (v["2006_2015"] or 0) > 0 and (v["dal_2016"] or 0) > 0 and v["p"] < 0.05 / prove)
    attivi = X[X.pattern != "doji"]
    insiemi = {"tutti": riga(X), "in_osservazione (senza doji)": riga(attivi),
               "ammessi oggi (senza doji, futures non concordi)": riga(attivi[~attivi.futures_concordi]),
               "vietati oggi (futures concordi)": riga(attivi[attivi.futures_concordi])}
    per_ticker = {t: riga(g) for t, g in attivi.groupby("ticker")}
    json.dump({"controllo_definizioni": {"finestre": provati, "diverse": diversi}, "prove": prove, "insiemi": insiemi, "pattern": tab,
               "per_ticker": per_ticker, "notte_contro_giorno": deriva}, open(out / "candele.json", "w"), indent=1, ensure_ascii=False)
    print(provati, diversi, prove); print(json.dumps(insiemi, indent=1)); print({k for k, v in tab.items() if v.get("funziona")})


if __name__ == "__main__":
    main()

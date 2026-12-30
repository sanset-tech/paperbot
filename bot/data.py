"""Dati di mercato: yfinance (reale), CSV (offline) o sintetico (solo test).

Ogni DataFrame ha indice DatetimeIndex (senza fuso) e colonne
Open, High, Low, Close, Volume, già rettificate per split e dividendi.
"""
from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)
COLS = ["Open", "High", "Low", "Close", "Volume"]
MANUAL_DIVIDENDS = Path(__file__).resolve().parent.parent / "dividendi_manuali.csv"
SAME_DIVIDEND_DAYS = 5  # due date di stacco più vicine di così sono lo stesso dividendo letto da due fonti


def clean(df: pd.DataFrame, ticker: str) -> pd.DataFrame:
    df = df.copy()
    df.index = pd.to_datetime(df.index)
    if df.index.tz is not None:
        df.index = df.index.tz_localize(None)
    df.index = df.index.normalize()
    df = df[~df.index.duplicated(keep="last")].sort_index()
    missing = [c for c in COLS if c not in df.columns]
    if missing:
        raise ValueError(f"{ticker}: colonne mancanti {missing}")
    df = df[COLS].astype(float)
    bad = df[["Open", "High", "Low", "Close"]].le(0).any(axis=1) | df[["Open", "High", "Low", "Close"]].isna().any(axis=1)
    if bad.any():
        log.warning("%s: scartate %d barre non valide", ticker, int(bad.sum()))
        df = df[~bad]
    # Coerenza High/Low (dati gratuiti a volte sono sporchi)
    df["High"] = df[["High", "Open", "Close"]].max(axis=1)
    df["Low"] = df[["Low", "Open", "Close"]].min(axis=1)
    df["Volume"] = df["Volume"].fillna(0)
    return df


def adjust(raw: pd.DataFrame, ticker: str, recent: pd.DataFrame | None = None) -> pd.DataFrame:
    """Rettifica per split e dividendi partendo da prezzi NON rettificati + 'Adj Close'.

    Yahoo a volte lascia vuoto (NaN) l'Adj Close o l'OHLC dell'ultima barra di una
    serie lunga, anche quando la stessa barra in una richiesta breve è completa
    (16/12/2026: barra del 15/12 scartata su tutti i 10 ETF con auto_adjust=True,
    mentre lab_data.py, che chiede 10 giorni non rettificati, l'aveva intera).
    - le barre con OHLC vuoto si riempiono con quelle di `recent` (richiesta breve), se ci sono;
    - il fattore di rettifica mancante si prende dalla barra precedente (cambia solo nei
      giorni di stacco dividendo: l'errore possibile è di una sola barra, poi Yahoo la corregge).
    """
    df = raw.copy()
    df.index = pd.to_datetime(df.index)
    if df.index.tz is not None:
        df.index = df.index.tz_localize(None)
    df.index = df.index.normalize()
    df = df[~df.index.duplicated(keep="last")].sort_index()
    px = ["Open", "High", "Low", "Close"]
    if recent is not None and not recent.empty:
        rec = recent.copy()
        rec.index = pd.to_datetime(rec.index)
        if rec.index.tz is not None:
            rec.index = rec.index.tz_localize(None)
        rec.index = rec.index.normalize()
        rec = rec[~rec.index.duplicated(keep="last")]
        holes = df.index[df[px].isna().any(axis=1) | df[px].le(0).any(axis=1)]
        fill = [d for d in holes if d in rec.index and rec.loc[d, px].notna().all() and (rec.loc[d, px] > 0).all()]
        for d in fill:
            for c in px + ["Volume", "Adj Close"]:
                if c in rec.columns:
                    df.loc[d, c] = rec.loc[d, c]
        if fill:
            log.warning("%s: barre incomplete completate dalla richiesta breve: %s",
                        ticker, ", ".join(str(d.date()) for d in fill))
    if "Adj Close" not in df.columns:
        return df[COLS]
    factor = df["Adj Close"] / df["Close"]
    miss = factor.isna() & df["Close"].notna()
    if miss.any():
        log.warning("%s: Adj Close mancante su %d barre (ultima %s), uso il fattore precedente",
                    ticker, int(miss.sum()), df.index[miss][-1].date())
    factor = factor.ffill().fillna(1.0)
    for c in px:
        df[c] = df[c] * factor
    return df[COLS]


def manual_dividends(path: Path = MANUAL_DIVIDENDS) -> dict:
    """Dividendi che Yahoo non riporta, scritti a mano con la fonte: {ticker: {"YYYY-MM-DD": $ per quota}}."""
    if not Path(path).exists():
        return {}
    out: dict = {}
    for r in pd.read_csv(path, comment="#").itertuples():
        out.setdefault(r.ticker, {})[str(pd.Timestamp(r.date).date())] = float(r.per_share)
    return out


def missing_dividends(manual: dict, yahoo: dict) -> dict:
    """Dei dividendi scritti a mano, solo quelli che Yahoo non ha (nemmeno con una data vicina)."""
    return {d: v for d, v in manual.items()
            if all(abs((pd.Timestamp(d) - pd.Timestamp(y)).days) > SAME_DIVIDEND_DAYS for y in yahoo)}


def apply_missing(df: pd.DataFrame, divs: dict) -> pd.DataFrame:
    """Rettifica i prezzi prima dello stacco, come fa Yahoo quando il dividendo ce l'ha:
    fattore = 1 - dividendo / chiusura della seduta prima dello stacco."""
    df = df.copy()
    for d, per in sorted(divs.items(), reverse=True):
        before = df.index < pd.Timestamp(d)
        if before.any() and (df.index >= pd.Timestamp(d)).any():  # prima dello stacco non c'è niente da rettificare
            df.loc[before, ["Open", "High", "Low", "Close"]] *= 1 - per / float(df.loc[before, "Close"].iloc[-1])
    return df


def load_yfinance(tickers, start, end=None) -> dict[str, pd.DataFrame]:
    try:
        import yfinance as yf
    except ImportError as e:
        raise RuntimeError("yfinance non installato: pip install yfinance") from e
    out, manual = {}, manual_dividends()
    for t in tickers:
        tk = yf.Ticker(t)
        raw = tk.history(start=start, end=end, auto_adjust=False, actions=True)
        if raw is None or raw.empty:
            log.error("%s: nessun dato da yfinance, escluso", t)
            continue
        recent = None
        if end is None:
            try:
                recent = tk.history(period="10d", interval="1d", auto_adjust=False, actions=False)
            except Exception as e:  # la richiesta breve è solo un rinforzo
                log.warning("%s: richiesta breve fallita (%s)", t, e)
        out[t] = clean(adjust(raw, t, recent), t)
        if t in manual and (miss := missing_dividends(manual[t], corporate_actions(raw)[0])):
            log.warning("%s: dividendi assenti su Yahoo, presi da %s: %s", t, MANUAL_DIVIDENDS.name, miss)
            out[t] = apply_missing(out[t], miss)
    return out


def corporate_actions(raw: pd.DataFrame | None) -> tuple[dict, dict]:
    """Da una storia Yahoo con actions=True: ({data: dividendo per quota}, {data: rapporto di split})."""
    if raw is None or raw.empty:
        return {}, {}
    idx = pd.to_datetime(raw.index)
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    days = idx.strftime("%Y-%m-%d")
    # le distribuzioni di plusvalenze degli ETF sono in una colonna a parte ma sono denaro incassato allo stesso modo
    paid = sum((raw[c].fillna(0).astype(float) for c in ("Dividends", "Capital Gains") if c in raw.columns),
               pd.Series(0.0, index=raw.index))
    split = raw["Stock Splits"].fillna(0).astype(float) if "Stock Splits" in raw.columns else pd.Series(0.0, index=raw.index)
    return ({d: float(v) for d, v in zip(days, paid) if v > 0},
            {d: float(v) for d, v in zip(days, split) if v > 0 and v != 1})


def load_actions(tickers, start) -> tuple[dict, dict]:
    """Dividendi e split degli ETF indicati da `start` in poi. Un errore di rete non ferma il bot:
    il ticker si salta e si ritenta alla prossima esecuzione."""
    divs, splits, manual = {}, {}, manual_dividends()
    try:
        import yfinance as yf
    except ImportError:
        return divs, splits
    for t in tickers:
        try:
            divs[t], splits[t] = corporate_actions(yf.Ticker(t).history(start=start, auto_adjust=False, actions=True))
        except Exception as e:
            log.warning("%s: dividendi e split non leggibili (%s), riprovo alla prossima esecuzione", t, e)
            continue  # senza l'elenco di Yahoo non si sa se quelli scritti a mano sono doppi
        divs[t].update(missing_dividends(manual.get(t, {}), divs[t]))
    return divs, splits


def load_csv(tickers, csv_dir) -> dict[str, pd.DataFrame]:
    out = {}
    for t in tickers:
        p = Path(csv_dir) / f"{t}.csv"
        if not p.exists():
            log.error("%s: file %s mancante, escluso", t, p)
            continue
        out[t] = clean(pd.read_csv(p, index_col=0, parse_dates=True), t)
    return out


def save_csv(data: dict[str, pd.DataFrame], csv_dir) -> None:
    Path(csv_dir).mkdir(parents=True, exist_ok=True)
    for t, df in data.items():
        df.to_csv(Path(csv_dir) / f"{t}.csv")


def synthetic(tickers, start="2010-01-01", end="2024-12-31", seed=42) -> dict[str, pd.DataFrame]:
    """Dati FINTI con regimi di trend, solo per test e demo. Nessun valore predittivo."""
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(start, end)
    out = {}
    for t in tickers:
        n = len(idx)
        regime = np.repeat(rng.normal(0.0003, 0.0009, n // 150 + 1), 150)[:n]
        vol = np.repeat(rng.uniform(0.007, 0.02, n // 200 + 1), 200)[:n]
        ret = regime + vol * rng.standard_t(4, n) / np.sqrt(2)
        close = 100 * np.exp(np.cumsum(ret))
        gap = rng.normal(0, vol * 0.4)
        open_ = np.r_[close[0], close[:-1]] * np.exp(gap)
        hi = np.maximum(open_, close) * np.exp(np.abs(rng.normal(0, vol * 0.5)))
        lo = np.minimum(open_, close) * np.exp(-np.abs(rng.normal(0, vol * 0.5)))
        df = pd.DataFrame({"Open": open_, "High": hi, "Low": lo, "Close": close,
                           "Volume": rng.integers(1e5, 1e6, n)}, index=idx)
        out[t] = clean(df, t)
    return out


def load(cfg: dict, start=None, end=None) -> dict[str, pd.DataFrame]:
    from .config import resolve
    d = cfg["data"]
    start = start or d["history_start"]
    src = d["source"]
    if src == "yfinance":
        data = load_yfinance(cfg["universe"], start, end)
    elif src == "csv":
        data = load_csv(cfg["universe"], resolve(cfg, d["csv_dir"]))
    elif src == "synthetic":
        data = synthetic(cfg["universe"])
    else:
        raise ValueError(f"sorgente dati sconosciuta: {src}")
    if not data:
        raise RuntimeError("nessun dato caricato")
    return data


def check_staleness(data: dict[str, pd.DataFrame], today: pd.Timestamp, max_days: int) -> list[str]:
    """Ritorna i ticker con dati troppo vecchi (feed rotto, delisting, ecc.)."""
    return [t for t, df in data.items() if (today - df.index[-1]).days > max_days]


def load_cash_rate(cfg: dict, start=None, end=None) -> pd.Series | None:
    """Tasso dei T-bill USA a 13 settimane (^IRX) come proxy del rendimento della liquidità.
    Se non disponibile si usa costs.cash_rate_fallback."""
    if cfg["data"]["source"] != "yfinance" or not cfg["costs"].get("cash_rate_ticker"):
        return None
    try:
        import yfinance as yf
        raw = yf.Ticker(cfg["costs"]["cash_rate_ticker"]).history(start=start or cfg["data"]["history_start"], end=end)
        if raw is None or raw.empty:
            return None
        s = raw["Close"] / 100.0
        s.index = pd.to_datetime(s.index).tz_localize(None).normalize()
        return s[s.between(0, 0.2)].sort_index()
    except Exception as e:  # il tasso è un dettaglio: non deve fermare il bot
        log.warning("tasso liquidità non disponibile (%s): uso il valore di riserva", e)
        return None

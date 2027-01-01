"""Dati per il Laboratorio (docs/lab_data.json): ultime candele giornaliere CHIUSE dei 18 ETF
e pattern delle candele riconosciuti con definizioni fisse, uguali ogni giorno.

Gira insieme ai prezzi in diretta. Il briefing delle 14:47 legge questo file invece di
scaricare i prezzi da solo (dal cloud Yahoo e Stooq spesso lo bloccano).
"""
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

UNIVERSE = ["SPY", "QQQ", "IWM", "DIA", "EFA", "EEM", "TLT", "GLD", "USO",
            "XLE", "XLF", "XLK", "XLV", "XLI", "XLY", "XLP", "XLU", "SMH"]

# Quadro di mercato prima dell'apertura USA: futures e mercati che trattano di notte o al mattino
MARKET = {"ES=F": "future S&P 500", "NQ=F": "future Nasdaq 100", "RTY=F": "future Russell 2000",
          "^VIX": "VIX (paura)", "^STOXX50E": "Euro Stoxx 50", "^N225": "Nikkei 225",
          "^TNX": "rendimento Treasury 10 anni", "CL=F": "petrolio WTI", "GC=F": "oro", "DX-Y.NYB": "dollaro (DXY)"}


def rsi(close: pd.Series, n: int) -> float:
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    v = 100 - 100 / (1 + up.iloc[-1] / dn.iloc[-1]) if dn.iloc[-1] > 0 else 100.0
    return round(float(v), 1)


def indicators(df: pd.DataFrame) -> dict:
    """Contesto oggettivo dell'ultima candela chiusa. Stesse formule ogni giorno."""
    c, h, l, o = df["Close"], df["High"], df["Low"], df["Open"]
    prev = c.shift(1)
    tr = pd.concat([h - l, (h - prev).abs(), (l - prev).abs()], axis=1).max(axis=1)
    atr14 = tr.ewm(alpha=1 / 14, adjust=False).mean().iloc[-1]
    hi20, lo20 = h.tail(20).max(), l.tail(20).min()
    out = {
        "rsi14": rsi(c, 14),
        "rsi2": rsi(c, 2),
        "atr_pct": round(float(100 * atr14 / c.iloc[-1]), 2),
        "gap_pct": round(float(100 * (o.iloc[-1] / c.iloc[-2] - 1)), 2),
        "ret_5g_pct": round(float(100 * (c.iloc[-1] / c.iloc[-6] - 1)), 2),
        "posizione_range20": round(float((c.iloc[-1] - lo20) / (hi20 - lo20)), 2) if hi20 > lo20 else 0.5,
        "sopra_media50": bool(c.iloc[-1] > c.rolling(50).mean().iloc[-1]) if len(c) >= 50 else None,
        "sopra_media200": bool(c.iloc[-1] > c.rolling(200).mean().iloc[-1]) if len(c) >= 200 else None,
    }
    if "Volume" in df and df["Volume"].tail(21).gt(0).all():
        out["volume_relativo"] = round(float(df["Volume"].iloc[-1] / df["Volume"].iloc[-21:-1].mean()), 2)
    return out


# Mercati che trattano quasi 24 ore su 24 nei giorni feriali: un prezzo più vecchio di MAX_ETA_ORE è un
# dato fermo (es. 27/11: futures fermi al 25/11 23:45 EST ma con seduta_di_oggi=true).
CONTINUI = {"ES=F", "NQ=F", "RTY=F", "CL=F", "GC=F", "DX-Y.NYB", "^VIX"}
MAX_ETA_ORE = 6.0


def quote_age(ticker: str, ts: pd.Timestamp, now: pd.Timestamp) -> tuple[float, bool]:
    """Età in ore dell'ultimo prezzo e se è da considerare vecchio (solo per i mercati continui)."""
    if ts.tzinfo is None:
        ts = ts.tz_localize("UTC")
    age = max(0.0, (now - ts).total_seconds() / 3600)
    return round(age, 1), bool(ticker in CONTINUI and age > MAX_ETA_ORE)


# Futures su indici: Yahoo cambia contratto in ES=F/NQ=F/RTY=F in momenti diversi per la serie giornaliera e per
# quella a 15 minuti (dicembre 2026: 15 min già su marzo dal 14/12, giornaliera su dicembre fino al 18/12), quindi
# "ultimo" e riferimento venivano da contratti diversi (+0,9 punti di variazione finta). Per questi si usa il
# contratto esplicito (es. ESH27.CME), lo stesso per ultimo e riferimento, scelto con la regola di rollover CME.
FUTURES_TRIMESTRALI = {"ES=F": "ES", "NQ=F": "NQ", "RTY=F": "RTY"}
MESI_TRIMESTRALI = {3: "H", 6: "M", 9: "U", 12: "Z"}
CODICI_MESE = "FGHJKMNQUVXZ"
# Petrolio (mensile, NYMEX) e oro (mesi attivi feb/apr/giu/ago/ott/dic, COMEX): stesso problema di rollover.
FUTURES_ALTRI = {"CL=F": ("CL", "NYM"), "GC=F": ("GC", "CMX")}


def terzo_venerdi(anno: int, mese: int) -> pd.Timestamp:
    primo = pd.Timestamp(anno, mese, 1)
    return primo + pd.Timedelta(days=(4 - primo.weekday()) % 7 + 14)


def contratto_attivo(radice: str, oggi) -> str:
    """Contratto trimestrale principale: si passa al successivo dal giorno di rollover CME, 8 giorni prima
    della scadenza (terzo venerdì di marzo, giugno, settembre, dicembre)."""
    oggi = pd.Timestamp(oggi).normalize()
    anno, mese = oggi.year, oggi.month
    while True:
        m = next((x for x in sorted(MESI_TRIMESTRALI) if x >= mese), None)
        if m is None:
            anno, mese = anno + 1, 1
            continue
        if oggi < terzo_venerdi(anno, m) - pd.Timedelta(days=8):
            return f"{radice}{MESI_TRIMESTRALI[m]}{anno % 100:02d}.CME"
        anno, mese = (anno, m + 1) if m < 12 else (anno + 1, 1)


def _codice(radice: str, anno: int, mese: int, borsa: str) -> str:
    return f"{radice}{CODICI_MESE[mese - 1]}{anno % 100:02d}.{borsa}"


def contratto_petrolio(oggi) -> str:
    """WTI: l'ultimo giorno di contrattazione del mese X è 3 giorni lavorativi prima del 25 del mese X-1
    (o dell'ultimo giorno lavorativo prima del 25). Si passa al mese successivo 7 giorni prima."""
    oggi = pd.Timestamp(oggi).normalize()
    anno, mese = oggi.year, oggi.month
    for _ in range(4):
        mese += 1
        if mese > 12:
            anno, mese = anno + 1, 1
        prec = pd.Timestamp(anno, mese, 1) - pd.Timedelta(days=1)          # mese X-1
        d25 = pd.Timestamp(prec.year, prec.month, 25)
        if d25.weekday() >= 5:
            d25 -= pd.offsets.BDay(1)
        ultimo = d25 - pd.offsets.BDay(3)
        if oggi < ultimo - pd.Timedelta(days=7):
            return _codice("CL", anno, mese, "NYM")
    raise ValueError("contratto petrolio non trovato")


def contratto_oro(oggi) -> str:
    """Oro: mesi attivi pari (feb, apr, giu, ago, ott, dic). Si passa al successivo 5 giorni prima
    dell'ultimo giorno lavorativo del mese precedente (primo avviso di consegna)."""
    oggi = pd.Timestamp(oggi).normalize()
    anno, mese = oggi.year, oggi.month
    for _ in range(8):
        mese += 1
        if mese > 12:
            anno, mese = anno + 1, 1
        if mese % 2:
            continue
        primo_avviso = pd.Timestamp(anno, mese, 1) - pd.offsets.BDay(1)
        if oggi < primo_avviso - pd.Timedelta(days=5):
            return _codice("GC", anno, mese, "CMX")
    raise ValueError("contratto oro non trovato")


def contratto_per(ticker: str, oggi):
    if ticker in FUTURES_TRIMESTRALI:
        return contratto_attivo(FUTURES_TRIMESTRALI[ticker], oggi)
    if ticker == "CL=F":
        return contratto_petrolio(oggi)
    if ticker == "GC=F":
        return contratto_oro(oggi)
    return None


def seduta_futures(ts: pd.Timestamp):
    """Data della seduta CME a cui appartiene una barra: Globex va dalle 18:00 alle 17:00 ET del giorno dopo."""
    if ts.tzinfo is None:
        ts = ts.tz_localize("UTC")
    return (ts.tz_convert("America/New_York") + pd.Timedelta(hours=7)).date()


# Ora di New York in cui la borsa fissa il settlement giornaliero (S&P/Nasdaq/Russell, petrolio, oro)
ORA_SETTLEMENT = {"ES=F": (16, 0), "NQ=F": (16, 0), "RTY=F": (16, 0), "CL=F": (14, 30), "GC=F": (13, 30)}


def variazione_futures(d: pd.DataFrame, m: pd.DataFrame, ora_settlement: tuple = (16, 0)):
    """Ultimo prezzo (barra 15 min più recente) e riferimento = settlement della seduta precedente
    (Close giornaliero dello STESSO contratto, riga con data < seduta dell'ultimo prezzo).
    Tra le 18:00 e mezzanotte ET Yahoo scrive nella riga di oggi l'ultimo prezzo della sera, non il settlement: il
    riferimento era uguale all'ultimo e la variazione sempre 0,00 (21, 22 e 23/12/2026). In quelle ore si usa il prezzo
    dello stesso contratto all'ora del settlement, segnato con riferimento_provvisorio."""
    if m is None or m.empty or d is None or d.empty:
        return None
    ts = m.index[-1]
    seduta = seduta_futures(ts)
    prima = d[[ix.date() < seduta for ix in d.index]]
    if prima.empty:
        return None
    last, ref = float(m["Close"].iloc[-1]), float(prima["Close"].iloc[-1])
    giorno, extra = prima.index[-1].date(), {}
    ny = m.index.tz_localize("UTC") if m.index.tz is None else m.index
    ny = ny.tz_convert("America/New_York")
    if ny[-1].date() == giorno:
        fino = m["Close"][[seduta_futures(t) == giorno and (t.date() < giorno or (t.hour, t.minute) < ora_settlement)
                           for t in ny]]
        if len(fino):
            ref = float(fino.iloc[-1])
        extra = {"riferimento_provvisorio": True}
    return {"ultimo": round(last, 3), "variazione_pct": round(100 * (last / ref - 1), 2),
            "riferimento": round(ref, 3), "riferimento_seduta": giorno.strftime("%Y-%m-%d"), "ts": ts, **extra}


def barra_da_quotazione(meta: dict | None) -> pd.DataFrame | None:
    """Ultimo prezzo con il suo orario vero, dai metadati della serie giornaliera di Yahoo, come barra unica.
    Serve quando le barre intraday dei futures mancano (dal 30/12/2026 16:15 UTC): il file ripiegava sulla riga
    giornaliera, senza orario ("00:00") e quindi sempre segnata vecchia. None se prezzo o orario mancano, e tra le 17:00
    e mezzanotte ET: lì serve il prezzo all'ora del settlement, che senza barre non c'è (la variazione sarebbe finta)."""
    prezzo, ts = (meta or {}).get("regularMarketPrice"), (meta or {}).get("regularMarketTime")
    if not prezzo or prezzo != prezzo or ts is None:
        return None
    ts = pd.Timestamp(ts, unit="s", tz="UTC") if isinstance(ts, (int, float)) else pd.Timestamp(ts)
    if ts is pd.NaT:
        return None
    ts = (ts.tz_localize("UTC") if ts.tzinfo is None else ts).tz_convert("America/New_York")
    return None if ts.hour >= 17 else pd.DataFrame({"Close": [float(prezzo)]}, index=pd.DatetimeIndex([ts]))


def riempi_chiusure_mercato(d: pd.DataFrame, m: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Yahoo può lasciare vuota la chiusura della seduta appena finita: dropna la toglieva e il riferimento diventava
    la chiusura di due sedute prima (23/12/2026: VIX +0,71% invece di -1,4%). La chiusura vuota di una seduta passata
    si prende dall'ultima barra a 15 minuti di quel giorno; la riga di oggi non si tocca. Ritorna le date riempite."""
    if m is None or m.empty or d.empty or d.index.tz is None or m.index.tz is None:
        return d, []
    d, date = d.copy(), []
    oggi = pd.Timestamp.now(tz=d.index.tz).date()
    giorni = m.index.tz_convert(d.index.tz).date
    for ix in d.index[d["Close"].isna()]:
        seduta = m["Close"][giorni == ix.date()]
        if ix.date() < oggi and len(seduta):
            d.at[ix, "Close"] = float(seduta.iloc[-1])
            date.append(ix.strftime("%Y-%m-%d"))
    return d, date


def riferimento_pubblicato(voce: dict | None, rif: str, oggi: str):
    """Se Yahoo non dà più la riga di una seduta già pubblicata come riferimento, il confronto tornava alla seduta prima
    (28/12/2026: Stoxx sul 23/12, 6241,50, con il 24/12, 6257,19, già pubblicato il 27/12: +0,29% invece di +0,04%).
    Ritorna (riferimento, data) già pubblicati se sono più recenti di `rif` e precedenti a oggi, altrimenti None."""
    ref, data = (voce or {}).get("riferimento"), (voce or {}).get("riferimento_seduta")
    return (float(ref), data) if ref and data and rif < data < oggi else None


def market_snapshot(pubblicato: dict | None = None) -> dict:
    """Variazione di ogni mercato rispetto alla sua ultima chiusura, al momento dell'esecuzione.
    `pubblicato`: mercato_pre_apertura dell'ultimo lab_data.json, per non perdere un riferimento già noto."""
    import yfinance as yf
    out = {}
    for t, name in MARKET.items():
        try:
            d = yf.Ticker(t).history(period="10d", interval="1d", auto_adjust=False)
            m = yf.Ticker(t).history(period="2d", interval="15m", auto_adjust=False)
        except Exception as e:
            print("errore", t, e)
            continue
        m = m.dropna(subset=["Close"]) if m is not None else m
        d, ricostruite = riempi_chiusure_mercato(d, m) if d is not None else (d, [])
        d = d.dropna(subset=["Close"]) if d is not None else d
        if d is None or len(d) < 2:
            continue
        # barre a 15 minuti ferme a una seduta prima della riga giornaliera (31/12/2026: Stoxx del 30/12 con
        # seduta_di_oggi=true): si usa la riga giornaliera, come quando mancano del tutto. L'ora resta 00:00.
        barre_ferme = bool(m is not None and not m.empty and d.index.tz is not None and m.index.tz is not None
                           and m.index[-1].tz_convert(d.index.tz).date() < d.index[-1].date()
                           and not contratto_per(t, pd.Timestamp.now(tz="America/New_York").tz_localize(None)))
        if barre_ferme:
            print("::warning::barre a 15 minuti ferme, uso la riga giornaliera:", t, m.index[-1], "->", d.index[-1].date())
            m = None
        last = float(m["Close"].iloc[-1]) if m is not None and not m.empty else float(d["Close"].iloc[-1])
        day = d.index[-1]
        today = pd.Timestamp.now(tz=day.tz).date() if day.tz is not None else pd.Timestamp.now().date()
        # seduta di oggi già iniziata: confronto con la chiusura precedente; altrimenti con l'ultima chiusura
        traded_today = day.date() == today
        ref = float(d["Close"].iloc[-2]) if traded_today else float(d["Close"].iloc[-1])
        rif = d.index[-2 if traded_today else -1].strftime("%Y-%m-%d")
        voce = (pubblicato or {}).get(t)
        # i futures hanno il loro riferimento (stesso contratto), calcolato sotto
        noto = None if contratto_per(t, today) else riferimento_pubblicato(voce, rif, today.strftime("%Y-%m-%d"))
        if noto:
            print("::warning::seduta assente su Yahoo, tengo il riferimento già pubblicato:", t, noto[1], "invece di", rif)
            ref, rif = noto
        out[t] = {"nome": name, "ultimo": round(last, 3), "variazione_pct": round(100 * (last / ref - 1), 2),
                  "seduta_di_oggi": traded_today,
                  "ora": (m.index[-1] if m is not None and not m.empty else day).strftime("%Y-%m-%d %H:%M %Z")}
        out[t].update({"riferimento": round(ref, 3), "riferimento_seduta": rif})
        if barre_ferme:
            out[t]["senza_barre_intraday"] = True
        if noto:
            out[t]["riferimento_conservato"] = True
            if voce.get("riferimento_provvisorio"):
                out[t]["riferimento_provvisorio"] = True
        if rif in ricostruite:
            out[t]["riferimento_provvisorio"] = True
            print("::warning::chiusura vuota su Yahoo, riferimento dai prezzi a 15 minuti:", t, rif)
        eta, vecchio = quote_age(t, m.index[-1] if m is not None and not m.empty else day,
                                 pd.Timestamp.now(tz="UTC"))
        out[t]["eta_ore"], out[t]["vecchio"] = eta, vecchio
        if t in FUTURES_TRIMESTRALI or t in FUTURES_ALTRI:
            # stesso contratto per ultimo e riferimento; se non riesce resta il calcolo generico, segnalato
            c = contratto_per(t, pd.Timestamp.now(tz="America/New_York").tz_localize(None))
            v, da_quotazione = None, False
            try:
                giornaliero = yf.Ticker(c)
                dc = giornaliero.history(period="10d", interval="1d", auto_adjust=False).dropna(subset=["Close"])
                mc = yf.Ticker(c).history(period="5d", interval="15m", auto_adjust=False)
                mc = mc if mc.empty else mc.dropna(subset=["Close"])
                if mc.empty:
                    mc, da_quotazione = barra_da_quotazione(giornaliero.get_history_metadata()), True
                v = variazione_futures(dc, mc, ORA_SETTLEMENT[t])
            except Exception as e:
                print("errore", c, e)
            if v:
                out[t].update({"ultimo": v["ultimo"], "variazione_pct": v["variazione_pct"], "contratto": c,
                               "riferimento": v["riferimento"], "riferimento_seduta": v["riferimento_seduta"],
                               "ora": v["ts"].strftime("%Y-%m-%d %H:%M %Z")})
                out[t].pop("riferimento_provvisorio", None)  # vale solo quello del contratto esplicito
                if v.get("riferimento_provvisorio"):
                    out[t]["riferimento_provvisorio"] = True
                out[t]["eta_ore"], out[t]["vecchio"] = quote_age(t, v["ts"], pd.Timestamp.now(tz="UTC"))
                if da_quotazione:
                    out[t]["senza_barre_intraday"] = True
                    print("::warning::barre a 15 minuti assenti su Yahoo, uso l'ultima quotazione:", c, out[t]["ora"])
            else:
                out[t]["contratto"] = None
                out[t]["contratto_non_verificato"] = True
        if t == "^VIX":
            out[t]["variazione_5g_pct"] = round(100 * (float(d["Close"].iloc[-1]) / float(d["Close"].iloc[-6]) - 1), 2) if len(d) >= 6 else None
    return out


def patterns(df: pd.DataFrame) -> list[dict]:
    """Pattern sull'ultima candela di df (colonne Open, High, Low, Close; almeno 25 righe)."""
    if len(df) < 25:
        return []
    o, h, l, c = (df[k].to_numpy() for k in ("Open", "High", "Low", "Close"))
    sma20 = df["Close"].rolling(20).mean().iloc[-1]
    up_trend = c[-1] > sma20
    body = abs(c - o)
    rng = h - l
    upper = h - pd.Series(o).combine(pd.Series(c), max).to_numpy()
    lower = pd.Series(o).combine(pd.Series(c), min).to_numpy() - l
    avg_body = body[-11:-1].mean()
    bull = c > o
    bear = c < o
    out = []

    def add(name, direction):
        out.append({"pattern": name, "direzione_attesa": direction})

    if rng[-1] > 0 and body[-1] <= 0.1 * rng[-1]:
        add("doji", "rialzo" if up_trend else "ribasso")
    if body[-1] > 0 and lower[-1] >= 2 * body[-1] and upper[-1] <= body[-1] and not up_trend:
        add("hammer", "rialzo")
    if body[-1] > 0 and upper[-1] >= 2 * body[-1] and lower[-1] <= body[-1] and up_trend:
        add("shooting star", "ribasso")
    if bear[-2] and bull[-1] and o[-1] <= c[-2] and c[-1] >= o[-2] and body[-1] > body[-2]:
        add("engulfing rialzista", "rialzo")
    if bull[-2] and bear[-1] and o[-1] >= c[-2] and c[-1] <= o[-2] and body[-1] > body[-2]:
        add("engulfing ribassista", "ribasso")
    if bear[-3] and body[-3] > avg_body and body[-2] < 0.3 * body[-3] and bull[-1] and c[-1] > (o[-3] + c[-3]) / 2:
        add("morning star", "rialzo")
    if bull[-3] and body[-3] > avg_body and body[-2] < 0.3 * body[-3] and bear[-1] and c[-1] < (o[-3] + c[-3]) / 2:
        add("evening star", "ribasso")
    if all(bull[-3:]) and c[-1] > c[-2] > c[-3] and o[-3] < o[-2] <= c[-3] and o[-2] < o[-1] <= c[-2]:
        add("three white soldiers", "rialzo")
    if all(bear[-3:]) and c[-1] < c[-2] < c[-3] and c[-3] <= o[-2] < o[-3] and c[-2] <= o[-1] < o[-2]:
        add("three black crows", "ribasso")
    if h[-1] < h[-2] and l[-1] > l[-2]:
        add("inside bar", "rialzo" if up_trend else "ribasso")
    return out


def clean_nan(x):
    """Il JSON non ammette NaN: i valori mancanti diventano null."""
    if isinstance(x, dict):
        return {k: clean_nan(v) for k, v in x.items()}
    if isinstance(x, list):
        return [clean_nan(v) for v in x]
    if isinstance(x, float) and x != x:
        return None
    return x


def closed_bars(df: pd.DataFrame, now_ny: pd.Timestamp) -> pd.DataFrame:
    """Toglie la candela di oggi se la seduta non è ancora chiusa (16:00 New York + margine)."""
    if len(df) and df.index[-1].date() == now_ny.date() and (now_ny.hour, now_ny.minute) < (16, 15):
        return df.iloc[:-1]
    return df


def carica_pubblicato(path: Path, chiave: str = "tickers") -> dict:
    """Sezione `chiave` (per ticker) dell'ultimo lab_data.json pubblicato ({} se manca o non è leggibile)."""
    try:
        return json.loads(path.read_text(encoding="utf-8")).get(chiave) or {}
    except (OSError, ValueError, AttributeError):
        return {}


def riempi_buchi(df: pd.DataFrame, pubblicate: list) -> tuple[pd.DataFrame, list[str]]:
    """Barre del tutto assenti DENTRO la serie prese dalle candele già pubblicate (23/12/2026 21:15 UTC: arrivata la
    barra del 23/12, mancava quella del 22/12, e pattern e gap si calcolavano sul 21/12). Volume = NaN: non è
    pubblicato. Se un giorno in comune ha una chiusura diversa di oltre l'1% (split) non si riempie nulla."""
    date = {ix.strftime("%Y-%m-%d"): ix for ix in df.index}
    primo, ultimo = min(date), max(date)
    if any(c[0] in date and abs(c[4] / float(df.loc[date[c[0]], "Close"]) - 1) > 0.01 for c in pubblicate):
        return df, []
    buchi = [c for c in pubblicate if c[0] not in date and primo < c[0] < ultimo]
    if not buchi:
        return df, []
    extra = pd.DataFrame([[*c[1:5], float("nan")] for c in buchi], columns=["Open", "High", "Low", "Close", "Volume"],
                         index=pd.DatetimeIndex([c[0] for c in buchi]).tz_localize(df.index.tz))
    return pd.concat([df, extra]).sort_index(), [c[0] for c in buchi]


def non_tornare_indietro(nuovi: dict, pubblicati: dict) -> list[str]:
    """Di notte Yahoo svuota per qualche ora la barra appena chiusa (23/12/2026: candela del 22/12 presente alle
    00:26 UTC, vuota alle 02:12 e 03:39): dropna la toglie e il file tornava alla seduta prima. Se la voce già
    pubblicata ha una candela più recente si tiene quella, intera (candele, pattern e indicatori coerenti).
    Modifica `nuovi` e ritorna i ticker conservati."""
    tenuti = []
    for t, v in nuovi.items():
        vecchia = pubblicati.get(t)
        if vecchia and vecchia.get("candele") and vecchia["candele"][-1][0] > v["candele"][-1][0]:
            nuovi[t] = {**vecchia, "candela_conservata": True}
            tenuti.append(t)
    return tenuti


def completa_chiusure(df: pd.DataFrame, pubblicata: dict | None, scarica_intraday) -> tuple[pd.DataFrame, list[str]]:
    """Yahoo può lasciare vuota SOLO la chiusura di una seduta finita (23/12/2026: 22/12 con apertura, massimo e
    minimo ma Close vuoto, 18 ETF su 18, ancora alle 13:55 UTC): dropna toglieva l'intera candela. Per le ultime 5
    sedute la chiusura mancante si prende dalla candela già pubblicata oppure, se non c'è, dall'ultimo prezzo a
    5 minuti di quella seduta (scarto tipico dall'ufficiale: pochi centesimi). Ritorna anche le date ricostruite
    dall'intraday; se il dato intraday manca la candela resta vuota, come prima."""
    ohl = df[["Open", "High", "Low"]].notna().all(axis=1)
    vuote = [ix for ix in df.index[-5:] if ohl[ix] and pd.isna(df.at[ix, "Close"])]
    if not vuote:
        return df, []
    df, stimate, intraday = df.copy(), [], None
    note = {c[0]: c[4] for c in (pubblicata or {}).get("candele", [])}
    gia_stimate = set((pubblicata or {}).get("chiusure_ricostruite", []))
    for ix in vuote:
        giorno = ix.strftime("%Y-%m-%d")
        if giorno in note:
            df.at[ix, "Close"] = note[giorno]
            if giorno in gia_stimate:
                stimate.append(giorno)
            continue
        if intraday is None:
            intraday = scarica_intraday()
            intraday = pd.Series(dtype=float) if intraday is None or intraday.empty else intraday["Close"].dropna()
        seduta = [v for t, v in intraday.items() if t.tz_convert("America/New_York").strftime("%Y-%m-%d") == giorno]
        if seduta:
            # mai fuori dal minimo-massimo ufficiali della giornata
            df.at[ix, "Close"] = min(max(float(seduta[-1]), df.at[ix, "Low"]), df.at[ix, "High"])
            stimate.append(giorno)
    return df, stimate


def main():
    import yfinance as yf
    now_ny = pd.Timestamp.now(tz="America/New_York")
    out = {"aggiornato_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "nota": "candele giornaliere chiuse (prezzi non rettificati), pattern calcolati sull'ultima candela chiusa",
           "tickers": {}}
    docs = Path(__file__).resolve().parent / "docs"
    pubblicati = carica_pubblicato(docs / "lab_data.json")
    for t in UNIVERSE:
        try:
            df = yf.Ticker(t).history(period="14mo", interval="1d", auto_adjust=False)
        except Exception as e:
            print("errore", t, e)
            continue
        if df is None or df.empty:
            continue
        df.index = pd.to_datetime(df.index).tz_convert("America/New_York")
        df = closed_bars(df[["Open", "High", "Low", "Close", "Volume"]], now_ny)
        try:
            df, stimate = completa_chiusure(
                df, pubblicati.get(t), lambda: yf.Ticker(t).history(period="5d", interval="5m", auto_adjust=False))
        except Exception as e:  # il recupero è un rinforzo: se fallisce si torna al comportamento di prima
            print("chiusura mancante non recuperata", t, e)
            stimate = []
        df = df.dropna()
        if len(df) < 25:
            continue
        reali, vecchia = df, pubblicati.get(t) or {}
        df, buchi = riempi_buchi(df, vecchia.get("candele") or [])
        stimate = sorted({*stimate, *(set(buchi) & set(vecchia.get("chiusure_ricostruite", [])))})
        sma20 = float(df["Close"].rolling(20).mean().iloc[-1])
        bars = [[ix.strftime("%Y-%m-%d")] + [round(float(v), 4) for v in row]
                for ix, row in df[["Open", "High", "Low", "Close"]].tail(10).iterrows()]
        out["tickers"][t] = {"candele": bars, "media20": round(sma20, 4),
                             "sopra_media20": bool(df["Close"].iloc[-1] > sma20), "pattern": patterns(df),
                             "indicatori": indicators(df)}
        if buchi:
            print("::warning::barra assente su Yahoo, ripresa dal file pubblicato:", t, ", ".join(buchi))
            out["tickers"][t]["barre_riprese"] = buchi
            v = indicators(reali).get("volume_relativo")  # solo volumi reali, come senza la barra ripresa
            if v is not None:
                out["tickers"][t]["indicatori"]["volume_relativo"] = v
        if stimate:
            out["tickers"][t]["chiusure_ricostruite"] = stimate
            print("::warning::chiusura vuota su Yahoo, ricostruita dai prezzi a 5 minuti:", t, ", ".join(stimate))
    tenuti = non_tornare_indietro(out["tickers"], pubblicati)
    if tenuti:
        print("::warning::barra più recente vuota su Yahoo, tengo la candela già pubblicata:", ", ".join(tenuti))
    last_days = {v["candele"][-1][0] for v in out["tickers"].values()}
    out["ultima_candela_chiusa"] = max(last_days) if last_days else None
    tk = out["tickers"].values()
    out["ampiezza_mercato"] = {
        "pct_sopra_media50": round(100 * sum(1 for v in tk if v["indicatori"]["sopra_media50"]) / max(1, len(tk))),
        "pct_sopra_media20": round(100 * sum(1 for v in tk if v["sopra_media20"]) / max(1, len(tk)))}
    try:
        out["mercato_pre_apertura"] = market_snapshot(carica_pubblicato(docs / "lab_data.json", "mercato_pre_apertura"))
    except Exception as e:  # il quadro di mercato è un extra: non deve bloccare le candele
        print("quadro di mercato non disponibile:", e)
    docs.mkdir(exist_ok=True)
    (docs / "lab_data.json").write_text(json.dumps(clean_nan(out), ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    print("ticker:", len(out["tickers"]), "ultima candela:", out["ultima_candela_chiusa"])


if __name__ == "__main__":
    main()

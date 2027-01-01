"""lab_data.json non deve tornare alla seduta prima se Yahoo svuota la barra appena chiusa (caso reale 23/12/2026)."""
import json
import sys
import types
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import lab_data  # noqa: E402


def _yf_finto(serie):
    class Ticker:
        def __init__(self, t):
            pass

        def history(self, **k):
            return serie["df"].copy()
    return types.SimpleNamespace(Ticker=Ticker)


def _serie(fine):
    idx = pd.bdate_range(end=fine, periods=60, tz="America/New_York")
    c = 100 + np.arange(60) * 0.5
    return pd.DataFrame({"Open": c - 0.2, "High": c + 1, "Low": c - 1, "Close": c, "Volume": 1e6}, index=idx)


def test_barra_svuotata_da_yahoo_non_fa_tornare_indietro(tmp_path, monkeypatch):
    serie = {"df": _serie("2026-12-22")}
    monkeypatch.setitem(sys.modules, "yfinance", _yf_finto(serie))
    monkeypatch.setattr(lab_data, "__file__", str(tmp_path / "lab_data.py"))
    monkeypatch.setattr(lab_data, "market_snapshot", lambda *a: {})
    monkeypatch.setattr(lab_data, "closed_bars", lambda df, now: df)
    out = tmp_path / "docs" / "lab_data.json"

    lab_data.main()  # 00:26 UTC: barra del 22/12 completa
    prima = json.loads(out.read_text(encoding="utf-8"))
    assert prima["ultima_candela_chiusa"] == "2026-12-22"

    serie["df"].iloc[-1] = np.nan  # 02:12 UTC: Yahoo la svuota
    lab_data.main()
    dopo = json.loads(out.read_text(encoding="utf-8"))
    assert dopo["ultima_candela_chiusa"] == "2026-12-22"
    spy = dict(dopo["tickers"]["SPY"])
    assert spy.pop("candela_conservata") is True
    assert spy == prima["tickers"]["SPY"]

    serie["df"] = _serie("2026-12-23")  # Yahoo torna a posto: vince il dato nuovo
    lab_data.main()
    fine = json.loads(out.read_text(encoding="utf-8"))
    assert fine["ultima_candela_chiusa"] == "2026-12-23"
    assert "candela_conservata" not in fine["tickers"]["SPY"]


def test_file_pubblicato_assente_o_rotto(tmp_path):
    assert lab_data.carica_pubblicato(tmp_path / "manca.json") == {}
    (tmp_path / "rotto.json").write_text("{", encoding="utf-8")
    assert lab_data.carica_pubblicato(tmp_path / "rotto.json") == {}


def _yf_chiusura_vuota(giornaliero, intraday):
    class Ticker:
        def __init__(self, t):
            pass

        def history(self, interval="1d", **k):
            return (intraday if interval == "5m" else giornaliero).copy()
    return types.SimpleNamespace(Ticker=Ticker)


def _prepara(tmp_path, monkeypatch, giornaliero, intraday):
    monkeypatch.setitem(sys.modules, "yfinance", _yf_chiusura_vuota(giornaliero, intraday))
    monkeypatch.setattr(lab_data, "__file__", str(tmp_path / "lab_data.py"))
    monkeypatch.setattr(lab_data, "market_snapshot", lambda *a: {})
    monkeypatch.setattr(lab_data, "closed_bars", lambda df, now: df)
    return tmp_path / "docs" / "lab_data.json"


def _leggi(out):
    return json.loads(out.read_text(encoding="utf-8"))


def _intraday(giorno, ultimo):
    idx = pd.date_range(f"{giorno} 09:30", periods=78, freq="5min", tz="America/New_York")
    return pd.DataFrame({"Close": [ultimo - 0.3] * 77 + [ultimo]}, index=idx)


def test_solo_chiusura_vuota_si_ricostruisce_dai_5_minuti(tmp_path, monkeypatch):
    """Caso reale 23/12: 22/12 con Open/High/Low/Volume presenti e Close vuoto, file pubblicato fermo al 21/12."""
    g = _serie("2026-12-22")
    g.iloc[-1, g.columns.get_loc("Close")] = np.nan
    vero = float(g["Open"].iloc[-1]) + 0.18
    out = _prepara(tmp_path, monkeypatch, g, _intraday("2026-12-22", vero))
    lab_data.main()
    r = _leggi(out)
    assert r["ultima_candela_chiusa"] == "2026-12-22"
    assert r["tickers"]["SPY"]["candele"][-1][4] == round(vero, 4)
    assert r["tickers"]["SPY"]["chiusure_ricostruite"] == ["2026-12-22"]
    lab_data.main()  # secondo giro: la chiusura viene dal file pubblicato, ma resta segnalata
    assert _leggi(out)["tickers"]["SPY"] == r["tickers"]["SPY"]


def test_chiusura_ufficiale_gia_pubblicata_non_viene_sostituita(tmp_path, monkeypatch):
    g = _serie("2026-12-22")
    out = _prepara(tmp_path, monkeypatch, g, _intraday("2026-12-22", 1.0))
    lab_data.main()
    prima = _leggi(out)["tickers"]["SPY"]
    g.iloc[-1, g.columns.get_loc("Close")] = np.nan
    lab_data.main()
    assert _leggi(out)["tickers"]["SPY"] == prima


def test_senza_intraday_resta_la_seduta_prima(tmp_path, monkeypatch):
    g = _serie("2026-12-22")
    g.iloc[-1, g.columns.get_loc("Close")] = np.nan
    out = _prepara(tmp_path, monkeypatch, g, pd.DataFrame())
    lab_data.main()
    assert _leggi(out)["ultima_candela_chiusa"] == "2026-12-21"


def test_barra_assente_in_mezzo_ripresa_dal_file_pubblicato(tmp_path, monkeypatch):
    """Caso reale 23/12 21:15 UTC: arriva la barra del 23/12 ma quella del 22/12 manca del tutto."""
    intera = _serie("2026-12-23")
    serie = {"df": intera.iloc[:-1]}
    monkeypatch.setitem(sys.modules, "yfinance", _yf_finto(serie))
    monkeypatch.setattr(lab_data, "__file__", str(tmp_path / "lab_data.py"))
    monkeypatch.setattr(lab_data, "market_snapshot", lambda *a: {})
    monkeypatch.setattr(lab_data, "closed_bars", lambda df, now: df)

    def giro(df):
        serie["df"] = df
        lab_data.main()
        return _leggi(tmp_path / "docs" / "lab_data.json")["tickers"]["SPY"]

    giro(intera.iloc[:-1])
    vuota = intera.copy()
    vuota.iloc[-2] = np.nan
    for bucata in (vuota, intera.drop(intera.index[-2])):  # anche al giro dopo la barra ripresa resta nel file
        spy = giro(bucata)
        assert spy.pop("barre_riprese") == ["2026-12-22"]
    atteso = giro(intera)  # Yahoo torna a posto: stesso risultato, senza segnalazione
    assert spy == atteso and "barre_riprese" not in atteso


def test_barra_assente_non_ripresa_se_i_prezzi_non_coincidono():
    df = _serie("2026-12-23")
    doppie = [[ix.strftime("%Y-%m-%d"), *(float(x) * 2 for x in r)]
              for ix, r in df[["Open", "High", "Low", "Close"]].tail(5).iterrows()]  # split 2:1
    assert lab_data.riempi_buchi(df.drop(df.index[-2]), doppie)[1] == []


def _vix(monkeypatch, chiusure, ieri=17.36):
    """Mercato finto (solo VIX): righe giornaliere fino a oggi e barre a 15 minuti di ieri e di oggi."""
    oggi = pd.Timestamp.now(tz="America/Chicago").normalize()
    giorni = [oggi - pd.Timedelta(days=k) for k in range(len(chiusure) - 1, -1, -1)]
    d = pd.DataFrame({"Close": chiusure}, index=pd.DatetimeIndex(giorni))
    m = pd.DataFrame({"Close": [17.6, ieri, 17.3, 17.12]}, index=pd.DatetimeIndex(
        [giorni[-2] + pd.Timedelta(hours=9), giorni[-2] + pd.Timedelta(hours=15),
         oggi + pd.Timedelta(minutes=15), oggi + pd.Timedelta(minutes=30)]))
    ticker = lambda t: types.SimpleNamespace(history=lambda interval, **k: (d if interval == "1d" else m).copy())
    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=ticker))
    monkeypatch.setattr(lab_data, "MARKET", {"^VIX": "VIX (paura)"})
    return lab_data.market_snapshot()["^VIX"], giorni[-2].strftime("%Y-%m-%d")


def test_chiusura_di_ieri_vuota_non_sposta_il_riferimento_di_due_sedute(monkeypatch):
    # 23/12/2026 13:30 UTC: chiusura del 22/12 vuota, VIX +0,71% (sul 21/12) invece di -1,38%
    v, ieri = _vix(monkeypatch, [16.0, 16.5, 17.39, 17.0, float("nan"), 17.12])
    assert v["variazione_pct"] == -1.38
    assert (v["riferimento"], v["riferimento_seduta"], v["riferimento_provvisorio"]) == (17.36, ieri, True)


def test_chiusura_ufficiale_presente_resta_il_riferimento(monkeypatch):
    v, ieri = _vix(monkeypatch, [16.0, 16.5, 17.39, 17.0, 17.4, 17.12])
    assert v["variazione_pct"] == -1.61 and v["riferimento_seduta"] == ieri and "riferimento_provvisorio" not in v
    # la riga di oggi vuota non viene inventata: il riferimento resta l'ultima chiusura
    v, ieri = _vix(monkeypatch, [16.0, 16.5, 17.39, 17.0, 17.4, float("nan")])
    assert v["seduta_di_oggi"] is False and v["riferimento_seduta"] == ieri


def test_seduta_sparita_non_sposta_il_riferimento_gia_pubblicato(monkeypatch):
    # 28/12/2026: chiusura Stoxx del 24/12 (6257,19) pubblicata il 27/12, poi riga assente su Yahoo: riferimento al 23/12
    oggi = pd.Timestamp.now(tz="Europe/Berlin").normalize()
    g = [oggi - pd.Timedelta(days=k) for k in (5, 4, 1, 0)]
    iso = [x.strftime("%Y-%m-%d") for x in g]
    m = pd.DataFrame({"Close": [6259.68]}, index=pd.DatetimeIndex([oggi + pd.Timedelta(minutes=1)]))

    def stoxx(giornaliere, voce):
        d = pd.DataFrame({"Close": list(giornaliere.values())}, index=pd.DatetimeIndex(list(giornaliere)))
        ticker = lambda t: types.SimpleNamespace(history=lambda interval, **k: (d if interval == "1d" else m).copy())
        monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=ticker))
        monkeypatch.setattr(lab_data, "MARKET", {"^STOXX50E": "Euro Stoxx 50"})
        return lab_data.market_snapshot({"^STOXX50E": voce})["^STOXX50E"]

    buco = {g[0]: 6200.0, g[1]: 6241.5, g[3]: 6259.68}
    pubblicata = {"riferimento": 6257.19, "riferimento_seduta": iso[2]}
    v = stoxx(buco, pubblicata)
    assert (v["variazione_pct"], v["riferimento"], v["riferimento_seduta"]) == (0.04, 6257.19, iso[2])
    assert v["riferimento_conservato"] is True and "riferimento_provvisorio" not in v
    assert stoxx(buco, v)["riferimento_seduta"] == iso[2]  # resta anche nei giri successivi
    # se Yahoo ridà la riga vince il dato nuovo; un riferimento più vecchio, di oggi o mancante non si usa
    v = stoxx({**{g[1]: 6241.5, g[2]: 6258.0}, g[3]: 6259.68}, pubblicata)
    assert v["riferimento"] == 6258.0 and "riferimento_conservato" not in v
    for voce in ({"riferimento": 1.0, "riferimento_seduta": iso[0]}, {"riferimento": 1.0, "riferimento_seduta": iso[3]}, {}):
        assert stoxx(buco, voce)["riferimento"] == 6241.5


def test_barre_ferme_alla_seduta_prima_non_passano_per_seduta_di_oggi(monkeypatch):
    # 31/12/2026 10:30-16:30 UTC: ultimo Stoxx delle 17:15 del 30/12 pubblicato con seduta_di_oggi=true (-0,05%)
    oggi = pd.Timestamp.now(tz="Europe/Berlin").normalize()

    def stoxx(giorni_fa, barre):
        g = [oggi - pd.Timedelta(days=k) for k in giorni_fa]
        d = pd.DataFrame({"Close": [6290.0, 6311.32, 6300.81]}, index=pd.DatetimeIndex(g))
        m = pd.DataFrame({"Close": [6308.33, 6302.5][:barre]},
                         index=pd.DatetimeIndex([g[1] + pd.Timedelta(hours=17), g[2] + pd.Timedelta(minutes=1)][:barre]))
        ticker = lambda t: types.SimpleNamespace(history=lambda interval, **k: (d if interval == "1d" else m).copy())
        monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=ticker))
        monkeypatch.setattr(lab_data, "MARKET", {"^STOXX50E": "Euro Stoxx 50"})
        return lab_data.market_snapshot()["^STOXX50E"], g[2].strftime("%Y-%m-%d")

    v, giorno = stoxx((3, 1, 0), 1)
    assert (v["ultimo"], v["variazione_pct"], v["seduta_di_oggi"]) == (6300.81, -0.17, True)
    assert v["ora"].startswith(giorno) and v["senza_barre_intraday"] is True
    # il giorno dopo, a mercato chiuso (1/1 01:39 UTC: +0,12% calcolato al contrario, 30/12 su 31/12)
    v, _ = stoxx((3, 2, 1), 1)
    assert (v["ultimo"], v["variazione_pct"], v["seduta_di_oggi"]) == (6300.81, 0.0, False)
    # con la barra di oggi il calcolo non cambia
    v, _ = stoxx((3, 1, 0), 2)
    assert (v["ultimo"], v["variazione_pct"]) == (6302.5, -0.14) and "senza_barre_intraday" not in v


def _es_senza_barre(monkeypatch, meta, barre=None):
    """ES con la serie a 15 minuti vuota, come risponde Yahoo dal 30/12/2026; righe giornaliere fino a oggi."""
    oggi = pd.Timestamp.now(tz="America/New_York").normalize()
    giorni = pd.DatetimeIndex([oggi - pd.DateOffset(days=k) for k in (3, 2, 1, 0)])
    g = pd.DataFrame({"Close": [7480.25, 7455.0, 7390.0, 7363.25]}, index=giorni)
    vuoto = pd.DataFrame({"Close": []}, index=pd.DatetimeIndex([], tz="America/New_York"))

    def ticker(t):
        return types.SimpleNamespace(
            history=lambda period, interval, auto_adjust: g if interval == "1d" else (vuoto if barre is None else barre),
            get_history_metadata=lambda: meta)
    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=ticker))
    monkeypatch.setattr(lab_data, "MARKET", {"ES=F": "future S&P 500"})
    return lab_data.market_snapshot()["ES=F"], oggi


def test_futures_senza_barre_usano_la_quotazione_con_il_suo_orario(monkeypatch):
    oggi = pd.Timestamp.now(tz="America/New_York").normalize()
    ora = oggi.replace(hour=4, minute=4, second=58)
    v, _ = _es_senza_barre(monkeypatch, {"regularMarketPrice": 7363.25, "regularMarketTime": ora})
    assert v["ultimo"] == 7363.25 and v["riferimento"] == 7390.0
    assert v["variazione_pct"] == round(100 * (7363.25 / 7390.0 - 1), 2)
    assert v["ora"].startswith(oggi.strftime("%Y-%m-%d") + " 04:04") and v["senza_barre_intraday"] is True
    assert v["contratto"].startswith("ES") and "contratto_non_verificato" not in v
    # l'età è quella vera della quotazione, non quella della mezzanotte
    assert abs(v["eta_ore"] - max(0, (pd.Timestamp.now(tz="UTC") - ora).total_seconds() / 3600)) < 0.2


def test_futures_senza_barre_e_senza_orario_restano_segnalati(monkeypatch):
    for meta in ({}, None, {"regularMarketPrice": 7363.25, "regularMarketTime": None}):
        v, _ = _es_senza_barre(monkeypatch, meta)
        assert v["contratto"] is None and v["contratto_non_verificato"] and "senza_barre_intraday" not in v


def test_quotazione_della_sera_non_usata_e_orario_epoch_accettato():
    ny = "America/New_York"
    for ora in ("17:00", "18:30", "23:45"):
        ts = pd.Timestamp(f"2026-12-30 {ora}", tz=ny)
        assert lab_data.barra_da_quotazione({"regularMarketPrice": 1.0, "regularMarketTime": ts}) is None
    ts = pd.Timestamp("2026-12-31 08:05", tz=ny)
    b = lab_data.barra_da_quotazione({"regularMarketPrice": 7363.25, "regularMarketTime": int(ts.timestamp())})
    assert b.index[0] == ts and b["Close"].iloc[0] == 7363.25


def test_con_le_barre_a_15_minuti_la_quotazione_non_si_usa(monkeypatch):
    oggi = pd.Timestamp.now(tz="America/New_York").normalize()
    barre = pd.DataFrame({"Close": [7400.0]}, index=pd.DatetimeIndex([oggi + pd.Timedelta(hours=1)]))
    v, _ = _es_senza_barre(monkeypatch, {"regularMarketPrice": 1.0, "regularMarketTime": oggi}, barre)
    assert v["ultimo"] == 7400.0 and "senza_barre_intraday" not in v

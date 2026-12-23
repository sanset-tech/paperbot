"""Test di scripts/staffetta.py con un orologio finto (nessuna rete, nessuna attesa vera).

Riproduce il ritardo reale dello scheduler: il ciclo '31 10' del 18/12/2026 è partito alle 16:24 UTC.
Con la staffetta i prezzi devono uscire ogni 15 minuti per tutta la finestra, senza buchi tra un job e
l'altro, e la staffetta si deve fermare da sola il venerdì sera.
"""
import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "staffetta", Path(__file__).resolve().parent.parent / "scripts" / "staffetta.py")
st = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(st)


def t(s):
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)


class Orologio:
    def __init__(self, inizio, durata_giro=timedelta(seconds=90)):
        self.ora, self.durata_giro, self.giri = inizio, durata_giro, []

    def adesso(self):
        return self.ora

    def dormi(self, s):
        assert s >= 0
        self.ora += timedelta(seconds=s)

    def giro(self, primo=False):
        # come ciclo_prezzi.sh: il primo giro di un job salta se l'ultimo ha meno di 15 minuti
        if primo and self.giri and self.ora - self.giri[-1] < timedelta(minutes=15):
            return
        self.giri.append(self.ora)
        self.ora += self.durata_giro


def catena(partenza, max_job=40):
    """Esegue job in fila finché la staffetta chiede un successore (il successore parte 1 min dopo)."""
    o, job = Orologio(partenza), 0
    while job < max_job:
        job += 1
        if not st.esegui(o.ora, o.adesso, o.dormi, o.giro, log=lambda *_: None):
            break
        o.ora += timedelta(minutes=1)
    return o, job


def test_finestra_salta_il_weekend():
    assert st.finestra(t("2026-12-18T22:00")) == (t("2026-12-21T10:30"), t("2026-12-21T21:20"))
    assert st.finestra(t("2026-12-21T12:00")) == (t("2026-12-21T10:30"), t("2026-12-21T21:20"))


def test_staffetta_copre_la_settimana_e_si_ferma_venerdi():
    # Avvio in ritardo come il 18/12 (16:24), ma di lunedì: da lì la staffetta va avanti da sola
    o, job = catena(t("2026-12-14T16:24"))
    giorni = {}
    for g in o.giri:
        assert g.weekday() < 5
        assert t(f"{g:%Y-%m-%d}T10:29") < g < t(f"{g:%Y-%m-%d}T21:20")
        giorni.setdefault(g.date(), []).append(g)
    # mar-ven: finestra intera, un giro ogni 15 minuti senza buchi (10:30 ... 21:15 = 44 giri)
    for d in ["2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18"]:
        gg = giorni[t(d + "T00:00").date()]
        assert len(gg) == 44, (d, len(gg))
        buchi = [b - a for a, b in zip(gg, gg[1:])]
        assert max(buchi) <= timedelta(minutes=16), (d, max(buchi))
    # si ferma venerdì sera: nessun job oltre ~21:20 + un'attesa
    assert o.ora < t("2026-12-19T03:30")
    assert job < 30


def test_domenica_sera_riparte_per_lunedi():
    o, _ = catena(t("2026-12-20T20:13"))
    lun = [g for g in o.giri if g.date() == t("2026-12-21T00:00").date()]
    assert lun[0] == t("2026-12-21T10:30") and len(lun) == 44


def test_niente_successore_nel_weekend_ne_se_il_giro_fallisce():
    # Job avviato venerdì alle 21:00: chiude la finestra e si ferma (weekend), senza successore
    o = Orologio(t("2026-12-18T21:00"))
    assert st.esegui(o.ora, o.adesso, o.dormi, o.giro, log=lambda *_: None) is False
    assert len(o.giri) == 2  # 21:00 e 21:15

    # Un giro che va in errore interrompe il job: nessun successore (nessuna catena a raffica)
    o = Orologio(t("2026-12-21T12:00"))

    def rotto(primo=False):
        raise RuntimeError("giro rotto")
    try:
        st.esegui(o.ora, o.adesso, o.dormi, rotto, log=lambda *_: None)
        assert False, "doveva propagare l'errore"
    except RuntimeError:
        pass


def test_job_di_lunedi_mattina_dorme_poi_lavora():
    o = Orologio(t("2026-12-21T07:45"))
    assert st.esegui(o.ora, o.adesso, o.dormi, o.giro, log=lambda *_: None) is True
    assert o.giri[0] == t("2026-12-21T10:30")
    assert o.ora == t("2026-12-21T13:30")  # 345 minuti esatti, poi il successore


def _sveglia():
    spec = importlib.util.spec_from_file_location("sv", Path(st.__file__).parent / "sveglia_bot.py")
    sv = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sv)
    return sv


def catena_bot(partenza, max_job=40):
    """Come quotes.yml: ogni job chiama la sveglia all'inizio (passo del workflow) e poi la staffetta."""
    sv, o, runs = _sveglia(), Orologio(partenza), [partenza]  # un giro del bot già fatto prima della partenza

    def sveglia():
        if sv.serve_avvio(o.ora, runs):
            runs.append(o.ora)
    for _ in range(max_job):
        sveglia()
        if not st.esegui(o.ora, o.adesso, o.dormi, o.giro, log=lambda *_: None, avvia_bot=sveglia):
            break
        o.ora += timedelta(minutes=1)
    return o, runs[1:]


def test_bot_avviato_una_volta_ogni_sera_verso_le_22_10_venerdi_compreso():
    # 21-22/12/2026: Paperbot arrivato alle 03:16 e 02:12 UTC invece che alle 22:07.
    # Tutte le partenze possibili, minuto per minuto: anche i cambi di job a cavallo delle 22:10
    for minuti in range(0, 346, 1):
        _, avvii = catena_bot(t("2026-12-14T12:00") + timedelta(minutes=minuti))
        assert [a.date().day for a in avvii] == [14, 15, 16, 17, 18], minuti
        for a in avvii:
            assert t(f"{a:%Y-%m-%d}T22:05") <= a <= t(f"{a:%Y-%m-%d}T22:11"), (minuti, a)


def test_venerdi_job_che_scade_prima_delle_22_10_passa_il_testimone():
    # job partito alle 16:00, scade alle 21:45: serve un successore solo per avviare il bot, poi ci si ferma
    o, avvii = catena_bot(t("2026-12-18T16:00"))
    assert avvii == [t("2026-12-18T22:10")]
    assert o.ora == t("2026-12-18T22:10")


def test_cambio_di_job_a_cavallo_delle_22_10_coperto_dalla_sveglia():
    # il job parte alle 22:10:20: ci pensa il passo 'sveglia' a inizio job, il cui limite deve precedere le 22:10
    sv = _sveglia()
    assert sv.ORA_LIMITE_UTC < st.ORA_BOT
    assert st.ora_bot(t("2026-12-18T22:10:20")) is None
    assert sv.serve_avvio(t("2026-12-18T22:10:40"), [t("2026-12-18T13:52")])
    assert not sv.serve_avvio(t("2026-12-18T22:40"), [t("2026-12-18T22:10:05")])  # niente doppio avvio

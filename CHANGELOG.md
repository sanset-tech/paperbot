# Registro modifiche

Ogni modifica automatica o manuale va annotata qui: data, area (tecnica / laboratorio / strategia),
cosa è cambiato, perché (con i numeri) e come annullarla. Regole: vedi `regole/governance` nel Laboratorio.

## 2027-01-01 — tecnica: il prezzo di ieri di un indice non passa più per seduta di oggi
- **Cosa**: in `lab_data.py` (`market_snapshot`), per VIX, Stoxx, Nikkei, Treasury e dollaro, se l'ultima barra a 15
  minuti è di una seduta precedente alla riga giornaliera più recente si usa la riga giornaliera, come già accadeva con
  le barre del tutto assenti. La voce porta `senza_barre_intraday: true` e il log un avviso. Con le barre aggiornate il
  calcolo è identico. Futures, filtri, bot, strategia e stato invariati. 1 test nuovo (fallisce sul codice vecchio),
  98 passano.
- **Perché**: il 31/12, in 26 aggiornamenti dalle 10:30 alle 16:30 UTC, lo Stoxx aveva il prezzo delle 17:15 del 30/12
  (6308,33, -0,05%) con `seduta_di_oggi: true`. Il 1/1 dalle 01:39 UTC dava +0,12%, cioè il 30/12 confrontato col 31/12
  (6300,81): variazione al contrario. Stesso difetto il 27/12 (-0,25%). Nessun altro indice colpito nella storia git.
- **Limite**: in questo caso l'ora pubblicata è 00:00 (l'orario vero del prezzo non è noto) e non è verificato se, a
  mercato aperto, Yahoo tenga aggiornata la riga giornaliera quando mancano le barre.
- **Annullare**: `git revert` di questo commit.

## 2026-12-31 — tecnica: futures leggibili anche quando Yahoo non dà le barre a 15 minuti
- **Cosa**: in `lab_data.py` (`barra_da_quotazione`, `market_snapshot`), se la serie a 15 minuti del contratto è vuota si
  usa l'ultima quotazione di Yahoo con il suo orario vero, stesso contratto e settlement della seduta precedente. La voce
  porta `senza_barre_intraday: true` e il log un avviso. Con le barre presenti il calcolo è identico. Tra le 17:00 e
  mezzanotte ET non si usa (manca il prezzo all'ora del settlement). Soglie, filtri, bot, strategia e stato invariati.
  4 test nuovi, 97 passano.
- **Perché**: dalle 16:30 UTC del 30/12 tutti e 5 i futures (ES, NQ, RTY, petrolio, oro) sono senza barre, a ogni
  intervallo da 1 a 60 minuti; VIX e SPY funzionano. Il file ripiegava sulla riga giornaliera: ora "00:00", contratto
  non verificato, `vecchio: true` anche con un prezzo di 40 minuti, quindi briefing senza futures. Prova su dati veri
  (ramo `prova/2026-12-31-futures-intraday`, 07:47 UTC): 5 su 5 con ora 02:04 ET ed età 0,7 ore; ES -0,38% (7363,25 su
  7391,50).
- **Limite**: la quotazione si aggiorna circa una volta l'ora (verso il minuto 04): alle 13:45 UTC può essere delle 13:05,
  prima dei dati macro delle 8:30 ET. `eta_ore` lo mostra. Se Yahoo toglie anche questa, si torna a `vecchio: true`.
- **Annullare**: `git revert` di questo commit.

## 2026-12-30 — tecnica: dividendi che Yahoo non riporta (DBC del 21/12)
- **Cosa**: nuovo `dividendi_manuali.csv` (data di stacco, ETF, importo, fonte). Un dividendo scritto lì si usa solo se
  Yahoo non ne ha uno entro 5 giorni: entra in cassa e rettifica i prezzi prima dello stacco, con la stessa formula di
  Yahoo. Formule, soglie e ordini invariati; cambia il dato di DBC su cui lavora il segnale. 3 test nuovi, 93 passano.
- **Perché**: primo giro con i dividendi (07:40 UTC): accreditati SPY e VNQ, non DBC. Yahoo non riporta lo stacco del
  21/12 (0,8643 $, confermato da Fidelity e CNBC). Senza rettifica la storia di DBC è sfasata di circa il 3% verso
  l'alto: momentum e confronto con la media a 200 giorni risultano peggiori del vero, a ridosso del ribilanciamento del
  4/1. I valori con e senza sono nel ramo `ricerca/2026-12-30-migliorie`.
- **Limite**: il file si compila a mano; un altro dividendo mancante si scopre solo controllando.
- **Annullare**: `git revert` di questo commit (l'accredito già fatto resta nello stato).

## 2026-12-30 — tecnica: i dividendi entrano nel portafoglio virtuale
- **Cosa**: a ogni giro il bot legge da Yahoo i dividendi degli ETF comprati e accredita in cassa quelli staccati e non
  ancora incassati (`PaperBroker.credit_dividends`, elenco `dividends` nello stato, riga nel report e casella nella
  dashboard). Incassa chi aveva le quote alla chiusura della seduta prima dello stacco. Ogni stacco una volta sola; se
  arriva in ritardo si correggono anche i giorni già scritti (`equity_curve`, `equity.csv`). Importi lordi. In più: se
  un ETF in portafoglio fa uno split non ancora processato, il bot si ferma senza toccare nulla (quote da correggere a
  mano). Strategia, segnali, ordini e backtest invariati. 8 test nuovi, 90 passano. Approvata dall'utente il 30/12.
- **Perché**: le posizioni restano ai prezzi reali, quindi allo stacco il prezzo scende senza contropartita; la cassa era
  uguale al centesimo a eseguiti + interessi. Mancavano DBC 0,8643 x 319 = 275,71, VNQ 0,7949 x 103 = 81,87 (stacco
  21/12) e SPY 2,3365 x 11 = 25,70 (18/12): 383,28 $, un terzo della perdita registrata. Equity al 29/12 da 48.869,94
  (-2,26%) a 49.253,22 (-1,49%). Il backtest usa prezzi rettificati e i dividendi li ha sempre contati.
- **Limite**: se il bot resta fermo più giorni a cavallo di uno stacco e in quei giorni compra lo stesso ETF, il prezzo di
  carico è già rettificato (scarto pari al dividendo). Il conto tattico, spento, non è coperto. Il conto paper di Alpaca
  non è toccato: si confrontano le quote, non la cassa.
- **Annullare**: `git revert` di questo commit e togliere la chiave `dividends` da `state/paper_state.json` (il codice
  vecchio non la riconosce) insieme agli importi accreditati.

## 2026-12-29 — tecnica: un riferimento di mercato già pubblicato non si perde se Yahoo toglie la seduta
- **Cosa**: in `lab_data.py` (`market_snapshot`, `riferimento_pubblicato`), per VIX, Stoxx, Nikkei, Treasury e dollaro, se
  il riferimento calcolato è di una seduta più vecchia di quello già in `docs/lab_data.json`, si tiene quello pubblicato
  con `riferimento_conservato: true` e un avviso nel log. Appena Yahoo ridà la riga vince il dato nuovo. Futures, filtri,
  bot, strategia e stato invariati. 1 test nuovo. Completa 2396448 (che riempie solo le chiusure con barre a 15 minuti).
- **Perché**: il 27/12 il file aveva la chiusura Stoxx del 24/12 (6257,19); il 28/12 dalle 10:30 UTC per tutta la seduta il
  riferimento è tornato al 23/12 (6241,50). Alle 13:30 UTC: +0,29% invece di +0,04%; a fine seduta +0,70% invece di +0,45%.
- **Limite**: serve che la chiusura sia stata pubblicata almeno una volta come riferimento. Non verificato se su Yahoo la
  riga fosse assente o vuota: la correzione copre entrambi i casi.
- **Annullare**: `git revert` di questo commit.

## 2026-12-27 — tecnica: VIX, Stoxx, Nikkei, Treasury e dollaro non usano più la chiusura di due sedute prima
- **Cosa**: in `lab_data.py` (`market_snapshot`), se la riga giornaliera di una seduta passata ha la chiusura vuota,
  si riempie con l'ultima barra a 15 minuti di quel giorno (`riempi_chiusure_mercato`), con
  `riferimento_provvisorio: true` e un avviso nel log. Tutti i mercati pubblicano ora `riferimento` e
  `riferimento_seduta`, prima presenti solo sui futures. Futures, filtri, bot, strategia e stato invariati. 2 test nuovi.
- **Perché**: `dropna` toglieva la riga e il riferimento diventava la chiusura della seduta precedente. Storia git: il
  23/12 per tutto il pre-apertura il VIX era confrontato con 17,00 (21/12) e non con 17,36 (22/12): alle 13:30 UTC
  +0,71% invece di -1,38%, segno sbagliato; Stoxx sul 21/12 (6160,50) invece che sul 22/12 (6173,30). Stesso difetto il
  16/12 alle 08:33 UTC (VIX su 24,61 invece di 25,40), rientrato entro le 13:33. Il filtro `vix_alto` usa il livello,
  non la variazione: non era toccato.
- **Limite**: che la riga arrivi con la chiusura vuota è provato sugli ETF lo stesso giorno, non su questi indici: se
  invece manca del tutto non si riempie, ma `riferimento_seduta` ora lo rende visibile. Ultima barra e chiusura
  ufficiale possono differire di poco (Nikkei 23/12: 0,09%).
- **Annullare**: `git revert` di questo commit.

## 2026-12-26 — tecnica: di sera la variazione dei futures non è più sempre 0,00%
- **Cosa**: in `lab_data.py` (`variazione_futures`), tra le 18:00 e mezzanotte di New York il riferimento di ES, NQ, RTY,
  petrolio e oro è il prezzo dello stesso contratto all'ora del settlement (16:00; petrolio 14:30; oro 13:30), segnato
  `riferimento_provvisorio: true`. Nelle altre ore il calcolo è identico: settlement ufficiale. Filtri, bot, strategia
  e stato invariati. 1 test nuovo (fallisce sul codice vecchio), 79 passano.
- **Perché**: in quelle ore Yahoo mette nella riga giornaliera di oggi l'ultimo prezzo della sera, non il settlement:
  ultimo e riferimento coincidevano e lab_data pubblicava 0,00% in tutti gli 11 giri serali dal 21 al 23/12 (es. 23/12
  18:30 ET 7454,50 su 7454,50 invece di +0,17% su 7441,50). Il pre-apertura non era toccato: dalle 02:30 ET il
  riferimento era giusto. Verifica su dati Yahoo veri (branch `prova/2026-12-26-es-sera`, esecuzione 51929011499):
  30 casi (5 contratti, 6 sere), scarto massimo dalla variazione vera 0,10 punti.
- **Limite**: tra mezzanotte e le 02:30 ET non ci sono letture per sapere quando Yahoo corregge la riga.
- **Annullare**: `git revert` di questo commit.

## 2026-12-23 — tecnica: lab_data.json riprende anche le barre assenti dentro la serie
- **Cosa**: `lab_data.py` riempie le barre del tutto assenti in mezzo alla serie con le candele già pubblicate (campo
  `barre_riprese`, avviso nel log). Il volume di quelle barre non è pubblicato: `volume_relativo` usa solo le barre
  reali. Se una chiusura in comune differisce di oltre l'1% (split) non si riempie nulla. Formule, filtri, bot,
  strategia e stato invariati. 2 test nuovi. Completa 71dae70 (barra più recente) e 61b043b (sola chiusura vuota).
- **Perché**: 23/12 alle 21:15 e 22:10 UTC c'era la candela del 23/12 ma mancava il 22/12 su 18 ETF su 18. Rispetto
  alla serie completa, ricostruita dalla storia git, i pattern del 23/12 erano sbagliati su 10 ETF (es. mancava
  l'engulfing rialzista su SPY, QQQ, XLE, XLK, SMH) e il gap di SMH risultava -5,92% invece di -1,24%.
- **Limite**: il 22/12 è già fuori dal file pubblicato: rientra quando Yahoo lo ridà, da lì non si perde più.
- **Annullare**: `git revert` di questo commit.

## 2026-12-23 — tecnica: lab_data.json non perde più la candela se Yahoo lascia vuota solo la chiusura
- **Cosa**: in `lab_data.py`, se una delle ultime 5 sedute finite ha apertura, massimo e minimo ma chiusura vuota, la
  chiusura si prende dalla candela già pubblicata oppure dall'ultimo prezzo a 5 minuti di quella seduta. Nel secondo
  caso il ticker porta `chiusure_ricostruite: [date]` e il log lo segnala. Appena Yahoo ridà la chiusura vince il dato
  ufficiale. Formule, filtri, bot, strategia e stato invariati. 3 test nuovi in `tests/test_lab_data.py`.
- **Perché**: 23/12 alle 13:55 UTC, diagnosi su GitHub (branch `prova/2026-12-23-barra-vuota`): SPY, SMH e TLT hanno per
  il 22/12 Open/High/Low/Volume e solo Close vuoto; `dropna` toglieva l'intera candela e il file era fermo al 21/12 in
  piena pre-apertura. Il 24/12 sarebbe rimasto un buco tra il 21 e il 23/12, con pattern, gap e medie sbagliati.
- **Limite**: la chiusura ricostruita non è quella d'asta: il 22/12 SPY 728,68 contro 728,70, SMH 443,93 contro 443,85,
  TLT 79,895 contro 79,88. Primo giro reale (14:00 UTC, commit a1b948f): 18 ETF su 18 con la candela del 22/12, pattern
  identici a bff9504, scarto massimo 0,036% (XLF). Un filtro al limite può cambiare: XLU passa sopra la media50 per un
  centesimo e l'ampiezza sale da 11% a 17%.
- **Annullare**: `git revert` di questo commit.

## 2026-12-23 — tecnica: la staffetta avvia Paperbot alle 22:10 UTC
- **Cosa**: `scripts/staffetta.py` alle 22:10 UTC lun-ven chiama `scripts/sveglia_bot.py`, che avvia Paperbot (azione
  `esegui`) solo se non è già partito dopo le 22:05 (il limite della sveglia passa da 22:30 a 22:05). Il venerdì la
  staffetta aspetta le 22:10 prima di fermarsi. I cron di Paperbot restano come riserva: un giro in più è innocuo.
  Bot, strategia, filtri e stato invariati. 3 test nuovi. Disattivata inoltre l'attività programmata esterna "avvio
  prezzi pomeriggio (riserva scheduler)": non riconosceva la staffetta e raddoppiava i giri dalle 16:14 UTC (21-22/12).
  Entrambe approvate dall'utente in chat il 23/12.
- **Perché**: cron di Paperbot in ritardo medio di 305 min su 5 giri (22:07 arrivato alle 03:16 il 22/12 e alle 02:12 il
  23/12), cioè nelle ore in cui Yahoo svuota la barra appena chiusa. Alle 21:29 e 00:26 UTC la barra era completa.
- **Annullare**: `git revert` di questo commit; l'attività programmata si riattiva dalle sue impostazioni.

## 2026-12-23 — tecnica: lab_data.json non torna più alla candela del giorno prima
- **Cosa**: in `lab_data.py`, se la barra più recente scaricata è più vecchia di quella già pubblicata in
  `docs/lab_data.json`, per quel ticker si tiene la voce pubblicata intera (candele, pattern, indicatori) con
  `candela_conservata: true`, e il log lo segnala. Appena Yahoo ridà la barra vince il dato nuovo. Formule, filtri,
  bot, strategia e stato invariati. Test nuovo `tests/test_lab_data.py` (fallisce sul codice vecchio).
- **Perché**: 23/12, candela del 22/12 presente su 18 ETF su 18 alle 00:26 UTC (commit bff9504), sparita alle 02:12
  (8f27667) e ancora assente alle 03:39 (49b794e): `ultima_candela_chiusa` tornata al 21/12. Negli stessi giri il bot
  scrive "scartate 1 barre non valide" su tutti i 10 ETF: Yahoo svuota la barra per qualche ora di notte. Stesso
  avviso il 17/12 02:18, 18/12 01:27 e 19/12 01:12. Il bot non ne risente (22/12 già processato alle 00:26), ma il
  briefing avrebbe potuto leggere segnali della seduta sbagliata.
- **Limite**: se la barra è vuota già al primo giro dopo la chiusura non c'è niente da conservare: arriva al giro dopo.
- **Annullare**: `git revert` di questo commit.

## 2026-12-21 — tecnica: "Prezzi in diretta" a staffetta, l'avvio non dipende più dal cron di GitHub
- **Cosa**: nuovo `scripts/staffetta.py`. Ogni job lavora 345 minuti: dalle 10:30 alle 21:20 UTC (lun-ven) fa un
  giro di prezzi ogni 15 minuti (10:30, 10:45 … 21:15); fuori da quella finestra dorme senza scaricare né
  pubblicare niente. Allo scadere avvia da solo il job successivo con il token interno di GitHub (`workflow_dispatch`,
  input `staffetta=si`). Il venerdì dopo le 21:20 si ferma; i cron `13 20 * * 0` (domenica) e `13 1 * * 1` (lunedì)
  la riavviano per il lunedì. I cron `31 10` e `1 16` ora avviano la staffetta invece dei cicli fissi e servono da
  riavvio se si interrompe; i giri di riserva singoli restano. Tutti nel gruppo `prezzi-ciclo`: mai due staffette
  insieme (i cron arrivati mentre è attiva vengono annullati dal job successivo: è normale). Il primo giro di ogni
  job salta se i prezzi hanno meno di 15 minuti, per non duplicare il giro al cambio di job. Bot, strategia, filtri e
  stato invariati. Test nuovi: `tests/test_staffetta.py` (orologio finto: settimana intera senza buchi, stop il
  venerdì, ripartenza domenica sera) e `tests/test_workflow_quotes.py`; 68 test passano.
- **Perché**: dal 10/12 GitHub consegna i cron con ore di ritardo. Il ciclo `31 10` è partito alle 16:45 (17/12) e
  alle 16:24 (18/12); il 18/12 i prezzi sono girati 5 volte su ~40 previste, nessuna durante l'apertura USA; il
  pre-apertura prima delle 13:45 c'è stato solo grazie ai giri Paperbot arrivati per caso alle 12:31-12:52. Gli
  avvii con `workflow_dispatch` invece partono subito (sveglia del 16/12 22:51). Costo: zero (repo pubblico, minuti
  Actions gratuiti), nessuna chiave o servizio esterno nuovo, nessun uso di Claude. Il prezzo è un job che dorme
  di notte (~13 ore lun-gio).
- **Annullare**: `git revert` di questo commit (tornano i due cicli fissi).

## 2026-12-19 — tecnica: stesso controllo di rollover anche per petrolio e oro
- **Cosa**: in `lab_data.py` anche CL=F e GC=F usano il contratto esplicito (`CLG27.NYM`, `GCG27.CMX`…) per ultimo
  e riferimento, come ES/NQ/RTY. Regole: WTI passa al mese successivo 7 giorni prima dell'ultima contrattazione
  (3 giorni lavorativi prima del 25 del mese precedente); oro solo mesi pari, cambio 5 giorni prima del primo
  avviso. 1 test nuovo, 61 test passano. Richiesta dell'utente del 19/12 ("applica i miglioramenti").
- **Perché**: dati Yahoo reali (branch `prova/2026-12-19-cl-gc`): CL=F giornaliero = contratto di gennaio
  (17/12 81,51), CL=F a 15 minuti = febbraio (80,69): stesso difetto dell'ES. Con la correzione il petrolio del
  18/12 è -0,27% (febbraio 80,69 su settlement febbraio 80,91). L'oro oggi è coerente (GC=F = GCG27 in entrambe).
  Petrolio e oro non entrano nei filtri del laboratorio ma il briefing li usa per USO/XLE/GLD.
- **Annullare**: `git revert` di questo commit.

## 2026-12-19 — tecnica: variazione dei futures ES/NQ/RTY con lo stesso contratto per ultimo e riferimento
- **Cosa**: in `lab_data.py` (`market_snapshot`) per ES=F, NQ=F e RTY=F ultimo prezzo e riferimento vengono ora dal
  contratto esplicito (es. `ESH27.CME`), scelto con la regola di rollover CME (si passa al trimestre successivo 8
  giorni prima del terzo venerdì di marzo/giugno/settembre/dicembre). Riferimento = settlement (Close giornaliero) della
  seduta CME precedente a quella dell'ultimo prezzo (Globex 18:00→17:00 ET, quindi dopo le 18:00 il riferimento è il
  settlement di oggi; lunedì quello di venerdì). Campi nuovi: `contratto`, `riferimento`, `riferimento_seduta`; se il
  contratto non si scarica resta il calcolo vecchio con `contratto_non_verificato: true`. Petrolio, oro e gli altri
  mercati invariati. 2 test nuovi con i dati reali del 18/12, 60 test passano.
- **Perché**: dati Yahoo reali (letti da un'esecuzione di prova su GitHub, branch `prova/2026-12-19-dati-es`): ES=F a
  15 minuti è passato al contratto di marzo il 14/12, la serie giornaliera è rimasta su dicembre fino al 18/12 (riga
  18/12 = 7215,06, la liquidazione di dicembre). Variazione pre-apertura di lab_data contro quella corretta (marzo su
  settlement marzo): 15/12 +1,42 → +0,55; 16/12 +1,42 → +0,48; 17/12 +2,19 → +1,32; 18/12 +0,79 → -0,07. Settlement
  marzo 15/12 6959,75 confermato da JBizNews. Senza correzione lunedì 21/12 il riferimento sarebbe stato ancora la
  liquidazione di dicembre (7215,06 contro 7372 di marzo): circa +2,2% finto e divieto gap_futures_forte sbagliato.
  Provato su GitHub con dati veri (branch `prova/2026-12-19-es-rollover`): ES 7373 su 7260,75 = +1,55% (marzo).
- **Annullare**: `git revert` di questo commit.

## 2026-12-16 — tecnica: il bot non scarta più l'ultima barra quando Yahoo la manda incompleta
- **Cosa**: `bot/data.py` scarica i prezzi NON rettificati (`auto_adjust=False`) e li rettifica da sé con
  `Adj Close / Close` (stesso calcolo di yfinance). Se manca l'`Adj Close` di una barra usa il fattore della
  barra precedente; se una barra ha OHLC vuoto la completa con una richiesta breve di 10 giorni (quella che
  usa già `lab_data.py`). Ogni intervento finisce nel log come WARNING. Strategia, stato, costi e stop
  invariati. 2 test nuovi in `tests/test_core.py`, 58 test passano.
- **Perché**: i giri Paperbot del 16/12 (02:12, 09:48, 10:18 UTC, tutti "success") scrivevano "scartate 1
  barre non valide" su tutti i 10 ETF e "Nessuna nuova barra chiusa (ultima: 2026-12-14)": la seduta del 15/12
  non è stata processata, mentre `lab_data.py` (richiesta breve non rettificata) aveva la candela 15/12
  completa. Il giro del 14/12 23:09 non aveva l'avviso. Causa esatta (Adj Close o OHLC vuoti) non
  riproducibile da qui: la correzione copre entrambi i casi e il log del prossimo giro dirà quale.
- **Annullare**: `git revert` di questo commit.

## 2026-12-15 — tecnica: Paperbot registra anche le candele chiuse del laboratorio
- **Cosa**: in `paperbot.yml` nuovo passo `python lab_data.py` dopo il bot (`continue-on-error`, saltato solo
  con l'azione `backtest`); `docs/lab_data.json` finisce nello stesso commit dello stato. Nessun cambiamento
  al bot, alla strategia, ai filtri o allo stato. Nuovo test `tests/test_workflow_paperbot.py` (fallisce sul
  workflow vecchio), 57 test passano.
- **Perché**: dalle 21:58 UTC di sabato 12/12 GitHub non ha creato nessuna esecuzione programmata (0 di
  Paperbot, 0 di 'Prezzi in diretta' lunedì 14/12, su ~44 previste). Lunedì i prezzi sono girati solo con un
  avvio manuale 17:18→21:03 UTC, finito prima delle 21:15 (16:15 New York), quindi la candela del 14/12 non è
  mai stata scritta: `ultima_candela_chiusa` ferma all'11/12 mentre il bot (avvio manuale 23:09) era già al
  14/12. Paperbot gira sempre dopo la chiusura: con questo passo la candela entra a ogni giro del bot, anche
  quando i cicli prezzi non partono (proposta già nella diagnostica del 13/12).
- **Annullare**: `git revert` di questo commit.

## 2026-12-11 — tecnica: sveglia di Paperbot dai prezzi in diretta
- **Cosa**: nuovo `scripts/sveglia_bot.py`, chiamato all'inizio di ogni esecuzione di `quotes.yml` (passo
  con `continue-on-error`, non può bloccare i prezzi; permesso `actions: write` aggiunto). Se dopo l'ultima
  chiusura lun-ven (22:30 UTC) non esiste nessuna esecuzione di Paperbot, la avvia con `workflow_dispatch`
  (azione `esegui`). Nessun cambiamento al bot, alla strategia o allo stato. 5 test nuovi
  (`tests/test_sveglia_bot.py`, orari reali del guasto), 55 test passano.
- **Perché**: dalle 07:57 UTC del 10/12 GitHub non ha creato nessuna esecuzione programmata per ~20 ore:
  saltati i giri di Paperbot delle 22:07 e 23:41 del 10/12 e delle 06:07 dell'11/12 (bot fermo al 09/12,
  recuperato a mano alle 07:39 UTC). Gli eventi di 'Prezzi in diretta' sono ripartiti prima (03:41, 05:44,
  06:33 UTC) e ogni giorno sono ~40 contro 3: con la sveglia il bot sarebbe ripartito alle 03:41.
  Limite: se GitHub non crea nessuna esecuzione di nessun workflow, la sveglia non può partire.
  Un giro in più è innocuo (solo barre chiuse, niente ordini Alpaca a mercato aperto, nei festivi "Nessuna nuova barra").
- **Annullare**: `git revert` di questo commit.

## 2026-11-28 — tecnica: prezzi di mercato fermi segnati come "vecchio"
- **Cosa**: in `lab_data.py` ogni voce di `mercato_pre_apertura` ha due campi nuovi: `eta_ore` (ore trascorse
  dall'ultimo prezzo al momento dell'esecuzione) e `vecchio` (vero se il mercato tratta quasi 24 ore su 24 —
  ES, NQ, RTY, petrolio, oro, dollaro, VIX — e il prezzo ha più di 6 ore). Nikkei, Stoxx e 10 anni hanno solo
  `eta_ore`. Nessun altro campo cambia. Nuovo test `test_prezzo_di_mercato_fermo_segnato_vecchio` (caso reale
  del 27/11), 50 test passano.
- **Perché**: due volte in due settimane il briefing ha trovato futures fermi presentati come freschi: 17/11
  (futures del giorno prima) e 27/11 (ES/NQ/RTY, petrolio, oro, dollaro fermi al 25/11 23:45 EST con
  `seduta_di_oggi=true`, quindi ~38 ore). Il briefing ha dovuto prenderli da fonti esterne. Con `vecchio=true`
  il briefing deve scartare il dato invece di usarlo per il filtro futures_concordi.
- **Annullare**: `git revert` di questo commit (i campi in più vengono ignorati da chi non li usa).

## 2026-11-25 — tecnica: cicli dei prezzi anticipati e con durata massima
- **Cosa**: in `quotes.yml` il primo ciclo passa da cron `1 12` a `31 10` (fine sempre 17:50 UTC), il secondo da
  `49 17` a `1 16` (fine 21:15 UTC). `scripts/ciclo_prezzi.sh` ora chiude il ciclo dopo al massimo 350 min
  (`DURATA_MAX_MIN`), così un avvio puntuale non viene ucciso dal timeout di 358 min. Il secondo ciclo, se arriva
  mentre il primo gira, resta in coda nel gruppo `prezzi-ciclo` e parte appena il primo finisce. Riserve invariate.
  Nuovo test `tests/test_ciclo_prezzi.py` (repository finto): fallisce con lo script vecchio, passa col nuovo (49 test).
- **Perché**: GitHub ha avviato il cron `1 12` alle 13:12 UTC il 23/11 e alle 13:11 il 24/11 (~70 min di ritardo),
  e le riserve `3,33 12` non sono mai state create: zero aggiornamenti tra 12:00 e 13:10, margine sulle 13:45 di
  soli ~33 min. Il ciclo in sé funziona: 32 (23/11) e 36 (24/11) commit di prezzi su 38 previsti, contro i 10 di prima.
  Con ~70 min di ritardo il primo ciclo partirà verso le 11:40, coprendo il pre-apertura.
- **Annullare**: `git revert` di questo commit.

## 2026-11-25 — tecnica
- **Paperbot, salvataggio più tenace**: 6 tentativi di push con attese crescenti (10-50 s) invece di 3 da 5 s.
  Motivo: esecuzione delle 00:30 UTC fallita per "Internal Server Error" di GitHub su tutti e 3 i push in 15 s.
  Nessun dato perso: era un giro senza nuove barre (24/11 già salvato alle 22:59 UTC), Alpaca allineato.
- Annullare: `git revert` di questo commit.

## 2026-11-21 — tecnica: prezzi in diretta con un ciclo invece che col solo cron
- **Cosa**: `quotes.yml` ora avvia due job lunghi che ripetono `live_quotes.py` + `lab_data.py` ogni 15 minuti
  con sleep e pubblicano a ogni giro (pull --rebase, 3 tentativi): cron `1 12` (fino alle 17:50 UTC) e
  `49 17` (fino alle 21:15 UTC), entrambi sotto il limite di 6 h per job. Logica in `scripts/ciclo_prezzi.sh`.
  I cron di prima (`7,22,37,52 13-21`, `3,33 12`) restano come riserva: un giro singolo, che salta da solo
  se i prezzi hanno meno di 10 minuti. Gruppo di concorrenza proprio (`prezzi-ciclo` per i cicli, unico per
  i giri di riserva) invece di `paperbot`, condiviso col bot: un ciclo di ore avrebbe bloccato il bot delle 22:07.
  Avvio manuale: un giro, oppure un ciclo con l'input `ciclo_fino_a` (HH:MM UTC).
  (Correzione successiva: il timeout di 358 min vale anche per l'avvio manuale con `ciclo_fino_a`; la prima
  prova del 21/11 è stata fermata dal timeout di 10 min dopo il primo giro.)
- **Perché**: API Actions, 18-20/11: 10 esecuzioni programmate create al giorno su 38 previste (11 il 18/11
  con un avvio manuale), **tutte riuscite, nessuna cancellata o fallita**: GitHub semplicemente non crea le altre
  (throttling dei cron frequenti, ~1 all'ora con 30-45 min di ritardo). I giri delle 12:03/12:33 non sono mai
  partiti; primo aggiornamento 13:05-13:11 UTC. Il gruppo condiviso non era la causa (zero cancellazioni), ma
  con un job lungo lo sarebbe diventato.
- Provato in locale contro un repository finto con push concorrenti: 5 giri pubblicati su 5, nessun conflitto.
- **Annullare**: `git revert` di questo commit (tornano i soli cron, con il gruppo `paperbot`).

## 2026-11-21 — tecnica: stato degli ordini Alpaca aggiornato
- **Cosa**: `bot/alpaca_bridge.py` a ogni esecuzione rilegge da Alpaca (`get_order_by_client_id`, solo
  lettura, anche a mercato aperto) gli ordini del registro ancora "inviato" e non in uno stato finale, e
  aggiorna `stato_alpaca` (ora scritto come `filled`, `accepted`… invece di `OrderStatus.X`), `qty_eseguita`,
  `prezzo_medio`. Stati finali: `filled` → stato "eseguito"; `canceled`/`expired`/`rejected`/`replaced` →
  "annullato". Gli ordini "eseguito"/"annullato" contano come già gestiti: mai reinviati.
- **Perché**: diagnosi 21/11: i 4 ordini di allineamento del 19/11 (DBC 272, EFA 95, SPY 13, VNQ 103)
  erano ancora "inviato"/`PENDING_NEW` dopo 5 esecuzioni, anche se la riconciliazione dava posizioni
  allineate. Lo stato si scriveva solo all'invio. Si sistemano da soli alla prossima esecuzione del bot.
- 3 test nuovi in `tests/test_alpaca.py` (registro reale del 19/11 col client finto): falliscono senza la
  correzione, 47/47 passano con.
- **Annullare**: `git revert` di questo commit (i campi in più nel registro vengono ignorati).

## 2026-11-19 — tecnica (richiesta dell'utente)
- **Conto ombra Alpaca, solo paper** (`bot/alpaca_bridge.py`, agganciato in `run_paper.py` dopo il salvataggio
  dello stato): gli ordini in coda del simulatore vengono replicati su Alpaca con `paper=True` fisso.
  BUY con stop → OTO con stop lato server (BRACKET solo se `alpaca.take_profit_r` è impostato: Alpaca vuole
  il take profit per il bracket), GTC perché con DAY lo stop scadrebbe a fine seduta. SELL → annulla gli
  stop aperti sul ticker, vende, e se la vendita è parziale rimette lo stop sul resto. Niente doppioni
  (client_order_id deterministico + registro `state/alpaca_orders.json`), errori registrati con al massimo
  3 tentativi, nessun invio a mercato aperto, riconciliazione posizioni simulatore/Alpaca a ogni esecuzione.
- La strategia di rotazione non usa stop: i suoi BUY restano ordini a mercato semplici, come nel backtest.
  `alpaca.stop_emergenza_pct` (spento) aggiungerebbe uno stop solo su Alpaca, fuori dal backtest.
- Senza `ALPACA_API_KEY`/`ALPACA_SECRET_KEY` nulla cambia: avviso nel log e solo simulazione interna.
- 15 test nuovi (`tests/test_alpaca.py`); su GitHub girano con la libreria alpaca-py vera.
- Annullare: `"alpaca": {"enabled": false}` in config.json, oppure `git revert` del commit.
- **Allineamento una tantum** (`alpaca.allineamento_iniziale: true`): compra su Alpaca le 4 posizioni che il
  simulatore aveva prima del collegamento (DBC 272, EFA 95, SPY 13, VNQ 103), solo la differenza rispetto a ciò
  che Alpaca ha già, senza stop (`stop_emergenza_pct` resta spento). Non si ripete: segno "completato" nel
  registro e client_order_id fisso `pb-main-allinea-<TICKER>`. Se un ticker ha un ordine in coda, viene rinviato.

## 2026-11-18 — tecnica
- **Prezzi in diretta**: cron spostati a minuti non tondi (`7,22,37,52 13-21`) e aggiunti due giri di
  pre-apertura (`3,33 12`). Motivo: diagnosi 17/11, solo 8 esecuzioni su 36 e prima esecuzione alle
  14:12 UTC, dopo il briefing delle 13:47 → futures vecchi nel briefing.
- **Paperbot**: cron `7 22`, `41 23`, `7 6` (prima `15 22`, `45 23`, `15 6`). Motivo: ritardo medio 53 min
  agli orari tondi.
- **Test nel repository** (`tests/test_core.py`, 24 test) e workflow `Test` a ogni modifica del codice,
  così ogni correzione automatica viene verificata anche su GitHub.
- **Workflow `Esperimento`**: confronta main con un branch di prova sugli stessi dati (dal 2005, 2015, 2021
  e ultimi 3 anni come verifica fuori campione) e dice se la modifica rispetta la governance. Non tocca lo stato.
- Annullare: `git revert` dei commit del 18/11.

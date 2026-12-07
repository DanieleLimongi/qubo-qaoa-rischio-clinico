# QUBO e QAOA per la selezione di variabili cliniche

[![verifica](https://github.com/DanieleLimongi/qubo-qaoa-rischio-clinico/actions/workflows/verifica.yml/badge.svg)](https://github.com/DanieleLimongi/qubo-qaoa-rischio-clinico/actions/workflows/verifica.yml)

Pacchetto di riproducibilità della tesi «Quantum AI per l'ottimizzazione combinatoria: QUBO e QAOA per la predizione del rischio clinico» (versione **v1.4**). La Sezione 5.7 della tesi cita la v1.3 (tag `v1.3`); la v1.4 aggiunge il servizio Dati, con cui i dataset si caricano dal portale.

La pipeline sceglie poche variabili cliniche fra molte. Il LASSO riduce le colonne a *n* candidate, il QUBO scrive la scelta di *k* variabili come problema di ottimizzazione, il QAOA lo risolve su un circuito quantistico simulato, con o senza errori, e la valutazione misura quanto prevede il gruppo restituito e lo confronta con l'ottimo esatto. Ogni stadio è un servizio REST in Docker; un portale web li collega.

I dati di MIMIC-IV **non** sono nel pacchetto, e nemmeno dati derivati a livello di permanenza o dati di esempio: chi ha l'accesso a PhysioNet prepara il proprio dataset con la Sezione 3.

## Verifica dei risultati, senza MIMIC-IV

Basta Python 3.8 o successivo, senza installare niente:

```bash
git clone https://github.com/DanieleLimongi/qubo-qaoa-rischio-clinico.git
cd qubo-qaoa-rischio-clinico
python3 verifica_risultati.py            # 480 controlli sulle tabelle del Capitolo 6
python3 verifica_risultati.py --tutti    # ogni valore, con il file da cui viene
```

Lo script ricalcola dal registro e dalle uscite degli esperimenti i numeri delle Tabelle 6.2–6.9 e della Figura 6.2, e li confronta con quelli della tesi a meno dell'arrotondamento: A3 e gli intervalli di Wilson dai conteggi, le statistiche di C3 dalle nove permutazioni, il caso uniforme dalle formule. Le AUC si confrontano con le uscite salvate, perché per ricalcolarle servono le predizioni dei singoli pazienti, che non si possono pubblicare. La Sezione 3.5 indica, per ogni tabella, il programma che la produce.

Le prove automatiche in `test/` costruiscono il QUBO di un problema 4×4 calcolato a mano e controllano ottimo, vincolo, passaggio all'hamiltoniana di Ising, invarianza del circuito senza errori per permutazione dei qubit e scelta del gruppo. GitHub le esegue a ogni modifica insieme allo script; in locale, con l'ambiente della Sezione 3.1: `.venv/bin/python -m unittest discover -s test -v`.

## 1. Avvio

Serve **Docker** con Compose (Docker Desktop su Windows e macOS); su Windows i comandi si danno da WSL o da Git Bash.

```bash
git clone https://github.com/DanieleLimongi/qubo-qaoa-rischio-clinico.git
cd qubo-qaoa-rischio-clinico
bash avvia.sh      # costruisce e avvia i cinque servizi e il portale
bash ferma.sh      # ferma tutto
```

I dataset si caricano dal portale, nel blocco **Dati**, in due modi:

| Modo | File | Che cosa fa il servizio Dati |
| --- | --- | --- |
| una tabella | un CSV o un Parquet, con la colonna dell'esito (0/1) e, se ci sono, quella dei gruppi e l'identificativo delle righe | la divide come nella tesi: un quinto delle righe nel test, con la stessa quota di esiti 1 e senza gruppi divisi fra sviluppo e test (seme 2026) |
| sviluppo e test già divisi | `sviluppo` e `test` con le stesse colonne e nessun gruppo in comune; `descrizione.json` facoltativo con `colonna_esito`, `colonna_gruppo` e le etichette delle colonne | li tiene come sono; è il caso dei tre file di `data/processed/preparato/` (Sezione 3) |

Le colonne diverse da esito, gruppi e identificativo sono le candidate, e devono essere numeri senza valori mancanti. Il servizio Dati controlla i file, li salva in `data/dataset/<nome>/` (esclusa da git) e calcola un'impronta del contenuto (SHA-256). Il portale tara α e gli strati per ogni problema (dataset, impronta, *n*, *k*) e li riusa solo con lo stesso dataset e la stessa impronta: dati diversi, anche sotto lo stesso nome, si tarano da capo. I file possono arrivare a 200 MB (`LIMITE_MB`); per un'altra cartella dei dataset: `DATI=/percorso/della/cartella docker compose up --build` dalla cartella `servizi/`.

- `avvia.sh` la prima volta costruisce le immagini (alcuni minuti); le volte successive parte in pochi secondi.
- Il **portale** è su http://localhost:8501. La pipeline è una catena di blocchi (Dati → LASSO → QUBO → QAOA → Valutazione) con tre regolatori: **K1** il numero di variabili candidate, **K2** la permutazione delle variabili sui qubit, **K3** gli errori del circuito. Nel blocco Dati si carica e si sceglie il dataset; con ▶ si avvia un'esecuzione; la prima volta che si usa un problema il portale tara α e gli strati (con 5 variabili, alcuni minuti), e poi li riusa. Il blocco Valutazione mostra le variabili scelte dal QAOA, gli indicatori A1–A3 e le AUC dell'ultima esecuzione.

| Servizio | Indirizzo | Che cosa fa |
| --- | --- | --- |
| Dati | http://localhost:8005 | carica, controlla e divide i dataset; ne calcola l'impronta |
| LASSO | http://localhost:8001 | riduce le colonne a *n* candidate (K1) |
| QUBO | http://localhost:8002 | taratura di α e matrice del problema, con la permutazione (K2) |
| QAOA | http://localhost:8003 | circuito simulato, con o senza errori (K3), e scelta del gruppo |
| Valutazione | http://localhost:8004 | AUC dei gruppi in validazione incrociata per paziente |
| Portale | http://localhost:8501 | collega i servizi, tara i parametri, tiene il registro |

Ogni servizio ha la documentazione delle chiamate in `/docs` (per esempio http://localhost:8003/docs) e lo stato in `/salute`.

## 2. Che cosa c'è

| Cartella o file | Contenuto |
| --- | --- |
| `verifica_risultati.py` | verifica dei numeri della tesi dal registro, senza dati né librerie |
| `test/`, `.github/workflows/` | prove automatiche e loro esecuzione su GitHub |
| `avvia.sh`, `ferma.sh` | avvio e arresto di servizi e portale (Sezione 1) |
| `servizi/` | Dati, LASSO, QUBO, QAOA, valutazione e portale, ciascuno con Dockerfile, librerie a versione fissa (`requirements.txt`) e una verifica (`verifica.py`); `docker-compose.yml` li avvia insieme |
| `sql/` | interrogazioni su MIMIC-IV v3.1 in BigQuery |
| `src/` | coorte, esito, divisione per paziente e dataset preparato |
| `mappa_codici_colonne.csv` | per ognuna delle 327 colonne candidate: tabella di MIMIC-IV, codice (itemid), forma ed etichetta |
| `reports/esperimenti_tesi/` | regia degli esperimenti (`regia.sh`, `regia.py`), controlli (`fase5/`), test finale con le sue uscite (`fase6/`), risultati aggregati, riassunti per dimensione e tempi (`log/`) |
| `reports/campagne/` | moduli delle campagne usati dalla regia |
| `reports/revisione_20261126/` | analisi a 12 variabili con cinque gruppi confrontati; censimento dei codici sul solo sviluppo |
| `data/esecuzioni_storetime/` | registro del portale con le esecuzioni del Capitolo 6 |
| `calibrazione_ibm_fez/` | calibrazione di ibm_fez del 26/02/2025, con la sua licenza |
| `requisiti/ambiente.txt` | versioni di tutte le librerie Python usate per regia e analisi |
| `pacchetto/` | programmi che generano la tabella dei codici e il pacchetto |

## 3. Riprodurre la tesi con MIMIC-IV

Servono l'accreditamento su PhysioNet per MIMIC-IV v3.1, un progetto Google Cloud con BigQuery collegato a `physionet-data`, Docker e Python 3.12. I calcoli della tesi sono stati eseguiti su un portatile Intel Core i7-1260P (16 processori logici, 7,6 GB di memoria) con Ubuntu 24.04 in WSL2.

### 3.1 Ambiente Python

Dalla radice del pacchetto:

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requisiti/ambiente.txt
```

I programmi si lanciano tutti dalla radice del pacchetto, con `.venv/bin/python`.

### 3.2 Dataset

Le query creano tabelle nel progetto `tesi-503322`, dataset `thesis_mimic`: prima di cominciare vanno sostituiti con i propri, per esempio con `sed -i 's/tesi-503322/IL-MIO-PROGETTO/g' sql/*.sql`. Le uscite grandi si esportano da BigQuery su Google Drive o Cloud Storage e poi si scaricano.

| Passo | Che cosa lanciare | Che cosa esce, e dove salvarlo |
| --- | --- | --- |
| 1 | scaricare da PhysioNet `icu/icustays.csv.gz` di MIMIC-IV v3.1 | `data/raw/icustays.csv.gz` |
| 2 | `.venv/bin/python src/build_cohort.py` | `data/processed/icu_cohort.csv.gz`: 74.829 permanenze di almeno 24 ore |
| 3 | caricare `icu_cohort.csv.gz` in BigQuery come tabella `thesis_mimic.icu_cohort` | — |
| 4 | in BigQuery, `sql/run_all.sql` (query 10–14; la 14 controlla il risultato), poi `sql/15_categorical_staging_24h.sql` e `sql/17_categorical_assemble_24h.sql` (la 16 è un controllo facoltativo) | tabella `icu_features_v5` → `data/raw/icu_features_v5.csv`; ultima selezione della 17 → `data/raw/icu_categorical_24h.csv` |
| 5 | in BigQuery, `sql/05_mortalita_coorte.sql` | `data/raw/icu_cohort_mortality.csv` |
| 6 | `.venv/bin/python src/apply_composite_target.py` | `data/processed/icu_modelling_v5.csv`, con l'esito composito: 74.581 permanenze di 54.376 pazienti |
| 7 | `.venv/bin/python src/build_modelling_dataset.py` | `data/processed/icu_dataset_v5.csv` |
| 8 | `.venv/bin/python src/evaluate_baseline.py` | `data/processed/split_v4.csv`: divisione per paziente (seme 2026), 59.417 permanenze di sviluppo e 15.164 di test |
| 9 | in BigQuery, `sql/45_candidati_storetime.sql` e `sql/46_testuali_storetime.sql` | `data/raw/lasso_pool/candidati.csv` e `data/raw/lasso_grezzo/testuali_60.csv` |
| 10 | `.venv/bin/python src/prepara_dataset.py --controllo` | `data/processed/preparato/`: `sviluppo.parquet`, `test.parquet` e `descrizione.json`, con 327 colonne candidate |

Il passo 10 applica le regole della preparazione (Appendice A della tesi) con vocabolari, mediane, medie e deviazioni standard stimati sul solo sviluppo. La classificazione dei codici (regole 2 e 3) è già in `reports/regola3_classificazione.csv`. Per ricalcolarla ci sono `sql/44_copertura_sviluppo_storetime.sql` e `sql/47_censimento_storetime.sql`, e il censimento sul solo sviluppo, la cui query si genera con `.venv/bin/python reports/revisione_20261126/censimento_sviluppo_sql.py`. Quest'ultima contiene gli identificativi delle permanenze di sviluppo: si lancia nel proprio progetto BigQuery e non va condivisa (`.gitignore` la esclude).

### 3.3 Esperimenti del Capitolo 6

Con il dataset preparato, per ogni dimensione (5, 10 e 12 variabili candidate) si lanciano due tempi:

```bash
bash reports/esperimenti_tesi/regia.sh 5           # LASSO, α, ottimo esatto, risolutori classici, angoli, strati e peso, C1, C2, AUC, riferimenti
bash reports/esperimenti_tesi/regia.sh 5 amplia    # controlli di α, C3 (permutazioni), C4 (intensità degli errori), registro
```

e lo stesso con `10` e `12`. In tutto ci vogliono circa 15 minuti a 5 variabili, 20 a 10 e poco meno di 2 ore a 12; la regia stampa a che punto è e quanto manca, e una fase si può rilanciare da sola (`.venv/bin/python -u reports/esperimenti_tesi/regia.py --n 10 --fase strati`). I numeri principali vanno in `reports/esperimenti_tesi/riassunto_n*.txt`, i tempi e i picchi di memoria in `log/n*/costi.tsv`, le esecuzioni nel registro del portale. La regia usa il codice dei servizi direttamente, senza Docker.

Poi:

- **Controlli** (calibrazione sullo sviluppo, misure e candidati, validazione incrociata annidata, LASSO con winsorizzazione, errori isolati, tabelle): `bash reports/esperimenti_tesi/fase5/esegui.sh`, circa mezz'ora.
- **Test finale:** `.venv/bin/python reports/esperimenti_tesi/fase6/test_finale.py` è l'unico programma che legge il test, e va eseguito una volta sola, alla fine. Le uscite della tesi sono in `fase6/test_finale.txt` e `test_finale.json`.
- **Cinque gruppi a 12 variabili:** `reports/revisione_20261126/regola5_n12_coppie.py` e `regola5_n12_p5.py`.

### 3.4 Verifiche dei servizi

Con il dataset preparato, dopo `bash avvia.sh` lo si carica dal blocco Dati con il nome `mimic`, come sviluppo e test già divisi (i tre file di `data/processed/preparato/`); il portale usa il registro della tesi (`data/esecuzioni_storetime/`). Le verifiche `servizi/*/verifica.py` confrontano i servizi avviati con i risultati della tesi, e quelle di LASSO, QUBO e valutazione leggono il dataset `mimic` (un altro nome con `--dataset`). Per esempio `.venv/bin/python servizi/qaoa/verifica.py --url http://localhost:8003 --esperimenti reports/esperimenti_tesi`; la verifica della valutazione non chiama mai `/test`. La verifica del portale avvia lavori e li registra: va lanciata con un registro separato e vuoto, `REGISTRO_CARTELLA=../data/esecuzioni_verifica docker compose up`, e poi `.venv/bin/python servizi/portale/verifica.py --carica data/processed/preparato`, che carica il dataset se manca.

Le probabilità del circuito sono esatte e i semi fissati: con le stesse versioni delle librerie i calcoli ridanno gli stessi valori, a meno degli arrotondamenti.

### 3.5 Dalla tesi al codice

| Nella tesi | File con i valori | Programma che li produce |
| --- | --- | --- |
| Tabella 6.1, colonne candidate | `reports/revisione_20261126/censimento_sviluppo.txt` | `censimento_sviluppo.py`, poi `src/prepara_dataset.py` (passo 10) |
| Figura 6.1, AUC al variare di α | `reports/esperimenti_tesi/alfa_n*.json` | `regia.sh <n>` |
| Tabella 6.2, α, strati e peso | `data/esecuzioni_storetime/tarature.jsonl`, `registro.jsonl` | `regia.sh <n>` e `regia.sh <n> amplia` |
| Tabella 6.3, indicatori A1–A3 | `registro.jsonl` (C1, C2), `tarature.jsonl` (modello completo) | `regia.sh <n>` |
| Tabella 6.4, errori e peso separati | `reports/esperimenti_tesi/fase5/rumore_isolato.json` | `fase5/esegui.sh` |
| Figura 6.2 (C4) e Tabella 6.5 (C3) | `registro.jsonl` | `regia.sh <n> amplia` |
| Tabelle 6.6 e 6.7, misure e gruppi confrontati | `fase5/candidati_misure.json` | `fase5/esegui.sh` |
| Tabella 6.8, AUC sullo sviluppo | `riferimenti_n*.json`, `registro.jsonl`, `tarature.jsonl` | `regia.sh <n>` |
| Tabella 6.9 e differenza sul test | `fase6/test_finale.json`, `test_finale.txt` | `fase6/test_finale.py`, una volta sola |
| Tabella B.2, variabili del LASSO | `reports/esperimenti_tesi/lasso_n12.json` | `regia.sh 12` |
| Tabelle B.3 e B.4, strati e peso, permutazioni di C3 | `tarature.jsonl`, `fase5/strati_tutte.tsv`, `fase5/tabelle.txt` | `fase5/tabelle.py` |
| Cinque gruppi a 12 variabili (Capitolo 6) | `reports/revisione_20261126/regola5_n12_*.json` | `regola5_n12_coppie.py`, `regola5_n12_p5.py` |

`verifica_risultati.py` confronta con la tesi i valori delle Tabelle 6.2–6.9 e della Figura 6.2.

## 4. Semi

| Uso | Seme |
| --- | --- |
| risolutore del LASSO (liblinear) | 0 |
| divisione per paziente fra sviluppo e test | 2026 |
| cinque parti della taratura di α e della valutazione | 2026 |
| altre divisioni dei pazienti nei controlli di α | 2027–2030 |
| permutazioni delle variabili sui qubit (C3) | 2026 |
| ripetizioni degli indicatori | 2026 |
| ripetizioni del criterio di peso e strati | 2027 |
| riferimento casuale | 2028 |
| bootstrap del test | 2026 |
| compilatore di Qiskit (`seed_transpiler`) | 1 |

## 5. Registro e calibrazione

`data/esecuzioni_storetime/registro.jsonl` ha una riga JSON per ogni esecuzione del Capitolo 6: C1, C2, le nove permutazioni di C3 e le cinque intensità di C4 a 5, 10 e 12 variabili, con configurazione, semi, tempi e risultati. `tarature.jsonl` ha, per ogni dimensione, α, gli strati e il peso scelti sul modello completo, tutte le 54 coppie di strati e peso e la disposizione sul processore. Il portale mostra queste esecuzioni nel registro e aggiunge in coda quelle lanciate da lì: per lasciare intatto il registro della tesi si avvia con un registro separato, `REGISTRO_CARTELLA=../data/esecuzioni_mie bash avvia.sh`. `verifica_risultati.py` segnala le voci aggiunte. Le righe della tesi sono state scritte prima del servizio Dati e non hanno l'impronta del dataset: il portale le mostra ma non le riusa, e al primo uso di un problema tara di nuovo α e gli strati.

`calibrazione_ibm_fez/conf_fez.json` e `props_fez.json` sono la calibrazione di ibm_fez del 26 febbraio 2025 distribuita con qiskit-ibm-runtime 0.50.0 (licenza Apache 2.0, in `LICENSE.txt`). I servizi la usano attraverso `FakeFez`; il modello sintetico degli errori ne prende le mediane.

## 6. Dati e riservatezza

Il repository non contiene dati di MIMIC-IV né identificativi di permanenze, ricoveri o pazienti: `pacchetto/costruisci.py` controlla ogni file prima di comporre il pacchetto. I file che si producono seguendo la Sezione 3 restano nel proprio ambiente autorizzato, e così i dataset caricati nel portale, che il servizio Dati salva in `data/dataset/` sul proprio computer; `.gitignore` esclude `data/raw/`, `data/processed/`, `data/dataset/` e la query generata con gli identificativi di sviluppo.

## 7. Licenza

Il codice è distribuito con licenza MIT (file `LICENSE`). La calibrazione in `calibrazione_ibm_fez/` mantiene la sua licenza Apache 2.0. MIMIC-IV non è incluso e si usa alle condizioni di PhysioNet.

"""Specifica congelata del pool candidato, versione 5.

Non legge MIMIC-IV. Contiene il dizionario delle feature e genera da quello la
SQL che le materializza, cosi' che specifica ed estrazione non possano
divergere: ogni modifica si fa qui e la SQL si rigenera.

DA DOVE VIENE QUESTO POOL
-------------------------
Il pool e' il risultato di una misura, non di una scelta a giudizio:

  1. `sql/00_coverage_census.sql` ha contato, per ognuno dei 5.431 itemid
     delle cinque tabelle di eventi (chartevents, labevents, inputevents,
     procedureevents, outputevents), SU QUANTI STAY DELLA COORTE ESISTE
     ALMENO UNA MISURA nelle prime 24 ore. Si conta il paziente, non la
     misura. 3.604 itemid compaiono almeno una volta: 2.025 con valore
     numerico (ramo numerico, questo file), 1.579 solo testuali (ramo
     categorico, src/build_categorical_spec.py). datetimeevents e
     ingredientevents sono escluse a monte: date e scomposizioni delle
     infusioni, non misure.
  2. Le regole R1-R7, applicate nell'ordine, riducono i 2.025 itemid numerici
     al pool. Il passaggio itemid per itemid e' in reports/numeric_triage.csv
     (src/build_numeric_triage.py).
  3. `sql/01b_source_overlap.sql` ha verificato che la trascrizione dei
     laboratori in chartevents aggiunge fra 0,15 e 0,65 punti di copertura e
     che il 99% degli stay che la possiede possiede anche il referto (R5).

LE REGOLE, NELL'ORDINE IN CUI SI APPLICANO
------------------------------------------
Nessuna regola usa il target. Ogni decisione del ramo numerico poggia su un
criterio esterno: orario del dato, un conteggio, le categorie del dizionario
MIMIC, formule pubblicate, scale validate, le definizioni di mimic-code.

  R1  DISPONIBILITA' AL MOMENTO DELLA PREVISIONE. Entra solo cio' che e'
      registrato in [intime, intime + 24h). Nessun codice ICD, nessuna
      comorbidita'. Itemid: 5.431 -> 3.604.
  R2  COPERTURA >= 80%, valutata sul SINGOLO itemid. Fra ptt (83,54%) e il
      catetere Foley (71,41%) gli unici itemid numerici sono Goal RASS e ST
      Segment Monitoring On (R3), Pain Level (R4) e NaCl 0,9% (gia' nei fluidi
      infusi): qualunque soglia fra 71,5% e 83,5% da' lo stesso pool, quindi
      il valore esatto non decide nulla. Non si uniscono itemid per far
      superare la soglia a un concetto: la diuresi esce.
      Numerici: 2.025 -> 76.
  R3  OGGETTO DELLA MISURA. Esce cio' che documenta il lavoro del personale e
      non lo stato del paziente: le 11 impostazioni del monitor (categoria
      "Alarms" del dizionario MIMIC) e Goal RASS, un obiettivo e non
      un'osservazione. I trattamenti di supporto d'organo non sono
      organizzazione del reparto: sono marcatori di insufficienza d'organo
      degli score validati (SOFA, OASIS) e restano, con is_treatment = 1.
      Numerici: 76 -> 64.
  R4  VALUTABILITA'. Esce il parametro che richiede la collaborazione del
      paziente, la cui assenza dipende dal livello di coscienza gia' in GCS e
      RASS. Nel ramo numerico all'80% non esclude nulla: dolore e forza
      muscolare cadono prima per R2. Numerici: 64 -> 64.
  R5  UNA MISURA, UNA SORGENTE. I 18 esami trascritti in chartevents
      (categoria "Labs") duplicano il referto di labevents: si tiene
      l'originale. Numerici: 64 -> 46.
  R6  RIDONDANZE. Escono quelle ALGEBRICHE: una variabile calcolata con una
      formula da altre presenti (anion gap, MCV, MCH, MCHC) o la stessa misura
      su una scala alternativa, dove si tiene quella standardizzata (PT ->
      INR). Restano quelle CLINICHE, variabili correlate ma misurate
      indipendentemente (map / sbp / dbp, creatinine / bun, braden / morse,
      le due code): scartarle e' il compito del termine di ridondanza del
      QUBO. Il criterio e' la formula con cui il dato e' prodotto, non la
      correlazione osservata. Numerici: 46 -> 41.
      CAVEAT: l'identita' algebrica vale sul singolo prelievo; fra le colonne
      aggregate, che prendono il peggiore in istanti diversi, la relazione e'
      forte ma non esatta.
  R7  UN CONCETTO, UNA FEATURE, riassunta dal valore peggiore nella finestra.
        b  scala validata: le sottoscale diventano il totale prescritto dagli
           autori (GCS 3, Braden 6, Morse 6). 41 itemid -> 29 concetti
        c  stesso concetto, strumenti diversi: al concetto gia' ammesso da R2
           si aggiungono i valori degli itemid della stessa grandezza secondo
           mimic-code (PA arteriosa, temperatura in C, secondo codice della FR)
        d  valore peggiore; due code quando la patologia e' bidirezionale,
           con criterio ancorato ad APACHE II: minimo e massimo per le
           variabili a cui lo score assegna punti in entrambe le direzioni
           (temperatura, PA media, FC, FR, sodio, potassio, creatinina,
           ematocrito, globuli bianchi). Fosforo, emoglobina e globuli rossi
           non sono nello score: una coda. 29 concetti -> 38 feature
      Emoglobina, ematocrito e globuli rossi restano tutti e tre: una volta
      esclusi MCV, MCH e MCHC nessuna formula li lega (ridondanza clinica, R6).

  Al pool si aggiungono 7 variabili di contesto (note all'ingresso, 100%) e
  4 trattamenti (l'assenza significa "non somministrato", non dato mancante):
  49 feature, 44 physiology-only.

DISTINZIONE FRA ESTRAZIONE E POOL
---------------------------------
`in_pool = 0` marca le colonne estratte ma non candidate della feature
selection, con la regola che le esclude in `excluded_by`. Il dataset di
modellazione non le contiene.

STORIA
------
  v3  rimosse per R6 rbc, mcv, mch, mchc, hematocrit, pt, total_co2,
      base_excess, anion_gap.
  v4  (18 settembre 2026) abolita l'eccezione per le componenti degli score
      (lactate, fio2, bilirubin sotto soglia).
  v5  (18 settembre 2026) soglia di copertura dal 60% all'80%: escono
      weight, o2_flow, ph, pco2, pao2; base_excess e total_co2 cadono gia'
      per copertura. hematocrit e rbc passano a R7. La diuresi esce per R2
      sul singolo itemid. Regole rinumerate nell'ordine di applicazione:
      vecchie R3 R1 R7 R8 R4 R6+R5 -> nuove R1 R2 R3 R4 R7 R6.
      Due code ancorate ad APACHE II: + hr_min, map_max, rr_min,
      potassium_min, creatinine_min, hemoglobin_max, wbc_min; phosphate_min
      esce (R7). Soglia > 0 di mimic-code per FC, FR e globuli bianchi.
      Ematocrito e globuli rossi tornano nel pool come ridondanza clinica:
      + hematocrit_min, hematocrit_max, rbc_min; hemoglobin_max esce (R7).
      (21 settembre 2026) GCS degli intubati: verbale 'No Response-ETT' ->
      GCS 15, convenzione di mimic-code (gcs.sql) da SAPS II.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

COHORT = "`tesi-503322.thesis_mimic.icu_cohort`"
DATASET = "tesi-503322.thesis_mimic"
ICU = "`physionet-data.mimiciv_3_1_icu"
HOSP = "`physionet-data.mimiciv_3_1_hosp"

# ---------------------------------------------------------------------------
# Il dizionario. Una riga per feature.
#
#   agg          worst  -> min o max secondo `direction`
#                sum    -> somma sulla finestra
#                any    -> binaria di presenza
#                static -> calcolata dalle tabelle anagrafiche
#                composite_min -> punteggio ricostruito e poi minimo
#   coverage     misurata da sql/01_concept_coverage.sql; None per le statiche
#                e per i trattamenti, dove l'assenza significa "non fatto"
#   score        lo score validato che contiene la variabile, se c'e'
# ---------------------------------------------------------------------------

R2_THRESHOLD = 80.0  # copertura minima del singolo itemid, in percento

F = dict  # alias per compattezza

FEATURES: list[dict] = [
    # ---------------------------------------------------------------- contesto
    F(feature="admission_urgent", domain="Context", concept="admission_urgent",
      source="admissions", itemids=[], agg="static", direction=None, unit="0/1",
      coverage=100.00, score="SAPS-II, OASIS", is_treatment=0,
      rationale="SAPS-II assegna punteggi diversi a ricovero medico, chirurgico "
                "programmato e chirurgico non programmato; OASIS ha elective "
                "surgery fra le sue dieci voci."),
    F(feature="age", domain="Context", concept="age",
      source="patients", itemids=[], agg="static", direction=None, unit="anni",
      coverage=100.00, score="SAPS-II, APACHE II, OASIS", is_treatment=0,
      rationale="Voce di punteggio in tutti gli score. In SAPS-II vale fino a 18 "
                "punti, il contributo singolo piu' alto dopo il GCS. Censurata a "
                "91 anni, perche' MIMIC porta a 91 ogni eta' superiore a 89."),
    F(feature="careunit_cardiac", domain="Context", concept="careunit_cardiac",
      source="icustays", itemids=[], agg="static", direction=None, unit="0/1",
      coverage=100.00, score=None, is_treatment=0,
      redundant_with="careunit_surgical",
      rationale="Le unita' cardiache concentrano degenze bimodali: brevissime "
                "dopo rivascolarizzazione, lunghissime nello shock cardiogeno. "
                "Nessuna variabile fisiologica esprime questa bimodalita'. "
                "Si sovrappone deliberatamente a careunit_surgical sulla CVICU."),
    F(feature="careunit_surgical", domain="Context", concept="careunit_surgical",
      source="icustays", itemids=[], agg="static", direction=None, unit="0/1",
      coverage=100.00, score="SAPS-II, OASIS", is_treatment=0,
      rationale="Il carattere chirurgico del ricovero e' gia' un termine di "
                "SAPS-II e OASIS; qui espresso attraverso l'unita' di ammissione."),
    F(feature="gender_m", domain="Context", concept="gender_m",
      source="patients", itemids=[], agg="static", direction=None, unit="0/1",
      coverage=100.00, score=None, is_treatment=0,
      rationale="Non e' nel pool per predire: l'associazione con la durata della "
                "degenza e' debole e incoerente. E' il controllo di equita': "
                "senza la colonna non si puo' verificare se il modello si "
                "comporta diversamente fra uomini e donne."),
    F(feature="n_prior_icu_stays", domain="Context", concept="n_prior_icu_stays",
      source="icustays", itemids=[], agg="static", direction=None, unit="conteggio",
      coverage=100.00, score=None, is_treatment=0,
      rationale="Affine ai chronic health points di APACHE II. Censurata a "
                "sinistra: MIMIC vede solo i ricoveri di quell'ospedale."),
    F(feature="pre_icu_hours", domain="Context", concept="pre_icu_hours",
      source="admissions", itemids=[], agg="static", direction=None, unit="ore",
      coverage=99.61, score="OASIS", is_treatment=0,
      rationale="Voce diretta di OASIS: pre-ICU in-hospital length of stay. "
                "Il trasferimento tardivo dal reparto e' marker di decorso "
                "peggiore. Negativa entro un'ora diventa 0, oltre diventa NULL: "
                "lo 0,39% mancante sono esattamente quelle inversioni vere fra "
                "admittime e intime, quindi la copertura sotto il 100% e' il "
                "meccanismo previsto e non una perdita di dato."),

    # ----------------------------------------------------------- antropometria
    F(feature="weight_admit", domain="Anthropometry", concept="weight",
      source="chartevents", itemids=[226512, 226531], agg="worst", direction="max",
      unit="kg", valid=(30.0, 300.0), coverage=67.32, score="KDIGO", is_treatment=0,
      convert={226531: "lbs_to_kg"},
      in_pool=0, excluded_by="R2",
      rationale="FUORI DAL POOL PER R2: 67,32% di copertura, sotto la soglia dell'80%. Resta nell'estrazione. "
                "Denominatore del criterio KDIGO sulla diuresi in mL/kg/h e del "
                "volume corrente nella ventilazione protettiva. L'altezza in "
                "MIMIC copre l'1,74% degli stay, quindi il BMI non e' costruibile."),

    # --------------------------------------------------------- cardiovascolare
    F(feature="hr_max", domain="Cardiovascular", concept="hr",
      source="chartevents", itemids=[220045], agg="worst", direction="max",
      unit="bpm", valid=(0.0, 300.0), valid_exclusive_min=True, coverage=99.90,
      score="SAPS-II, APACHE II, OASIS, SIRS", is_treatment=0,
      rationale="Voce di punteggio in tutti gli score e criterio SIRS sopra i 90 "
                "bpm. Il massimo e' fragile: una salva di tachicardia produce lo "
                "stesso valore di venti ore di tachicardia sostenuta."),
    F(feature="hr_min", domain="Cardiovascular", concept="hr",
      source="chartevents", itemids=[220045], agg="worst", direction="min",
      unit="bpm", valid=(0.0, 300.0), valid_exclusive_min=True, coverage=99.90,
      score="SAPS-II, APACHE II", is_treatment=0, second_tail=True,
      rationale="SECONDA CODA (R7): APACHE II assegna punti a entrambi gli estremi. La bradicardia e' punita da APACHE II "
                "sotto i 55 bpm. Lo zero e' escluso come in mimic-code: e' un "
                "artefatto del monitor, non una misura."),
    F(feature="map_min", domain="Cardiovascular", concept="map",
      source="chartevents", itemids=[220052, 220181, 225312], agg="worst",
      direction="min", unit="mmHg", valid=(20.0, 300.0), coverage=99.87,
      score="SOFA, APACHE II, OASIS", is_treatment=0,
      rationale="Componente cardiovascolare del SOFA, soglia dei 70 mmHg. "
                "La perfusione d'organo e' determinata dalla media."),
    F(feature="map_max", domain="Cardiovascular", concept="map",
      source="chartevents", itemids=[220052, 220181, 225312], agg="worst",
      direction="max", unit="mmHg", valid=(20.0, 300.0), coverage=99.87,
      score="APACHE II", is_treatment=0, second_tail=True,
      rationale="SECONDA CODA (R7): APACHE II assegna punti a entrambi gli estremi. L'ipertensione severa (media oltre 110 "
                "mmHg) e' punita quanto l'ipotensione."),
    F(feature="sbp_min", domain="Cardiovascular", concept="sbp",
      source="chartevents", itemids=[220050, 220179, 225309], agg="worst",
      direction="min", unit="mmHg", valid=(30.0, 300.0), coverage=99.85,
      score="SAPS-II, LODS, qSOFA", is_treatment=0, redundant_with="map_min",
      rationale="Voce 3 di SAPS-II e componente di LODS e qSOFA, i tre score che "
                "la v1 non poteva calcolare. Collineare con map_min per "
                "costruzione: e' una ridondanza dichiarata."),
    F(feature="dbp_min", domain="Cardiovascular", concept="dbp",
      source="chartevents", itemids=[220051, 220180, 225310], agg="worst",
      direction="min", unit="mmHg", valid=(10.0, 200.0), coverage=99.85,
      score=None, is_treatment=0, redundant_with="map_min",
      rationale="Con la sistolica ricostruisce la pressione differenziale, che e' "
                "proxy della gittata sistolica e non e' deducibile dalla media."),
    F(feature="lactate_max", domain="Cardiovascular", concept="lactate",
      source="labevents", itemids=[50813], agg="worst", direction="max",
      unit="mmol/L", valid=(0.1, 30.0), coverage=59.05, score="Sepsis-3",
      is_treatment=0, in_pool=0, excluded_by="R2",
      rationale="FUORI DAL POOL PER R2: 59,05% di copertura, sotto la soglia dell'80%."
                " Entrava per l'eccezione per le componenti degli score (criterio Sepsis-3), abolita il "
                "18 settembre 2026. Resta nell'estrazione."),

    # -------------------------------------------------------------- respiratorio
    F(feature="spo2_min", domain="Respiratory", concept="spo2",
      source="chartevents", itemids=[220277], agg="worst", direction="min",
      unit="%", valid=(50.0, 100.0), coverage=99.87, score=None, is_treatment=0,
      redundant_with="pao2_min",
      rationale="Surrogato validato della PaO2 quando manca l'emogas (rapporto "
                "SpO2/FiO2, Rice 2007). Il minimo e' l'unico riassunto sensato: "
                "una media normale nasconde l'episodio ipossiemico."),
    F(feature="rr_max", domain="Respiratory", concept="rr",
      source="chartevents", itemids=[220210, 224690], agg="worst", direction="max",
      unit="atti/min", valid=(0.0, 70.0), valid_exclusive_min=True, coverage=99.75,
      score="APACHE II, OASIS, SIRS, qSOFA", is_treatment=0,
      rationale="Voce di APACHE II e OASIS, criterio SIRS sopra 20 e componente "
                "del qSOFA. E' il parametro vitale registrato con piu' rumore."),
    F(feature="rr_min", domain="Respiratory", concept="rr",
      source="chartevents", itemids=[220210, 224690], agg="worst", direction="min",
      unit="atti/min", valid=(0.0, 70.0), valid_exclusive_min=True, coverage=99.75,
      score="APACHE II", is_treatment=0, second_tail=True,
      rationale="SECONDA CODA (R7): APACHE II assegna punti a entrambi gli estremi. La bradipnea (sotto 12 atti/min) segnala "
                "depressione respiratoria. Nel paziente ventilato la frequenza "
                "risente dell'impostazione del ventilatore: confondente "
                "dichiarato. Lo zero e' escluso come in mimic-code."),
    F(feature="o2_flow_max", domain="Respiratory", concept="o2_flow",
      source="chartevents", itemids=[223834], agg="worst", direction="max",
      unit="L/min", valid=(0.0, 100.0), coverage=60.83, score=None, is_treatment=1,
      in_pool=0, excluded_by="R2",
      rationale="FUORI DAL POOL PER R2: 60,83% di copertura, sotto la soglia dell'80%. Resta nell'estrazione. "
                "Flusso di ossigeno erogato: livello di supporto respiratorio "
                "nella fascia intermedia fra aria ambiente e ventilazione. E' una "
                "dose prescritta, quindi is_treatment = 1."),
    F(feature="fio2_max", domain="Respiratory", concept="fio2",
      source="chartevents", itemids=[223835], agg="worst", direction="max",
      unit="%", valid=(21.0, 100.0), coverage=52.59, score="SOFA, SAPS-II",
      is_treatment=0, in_pool=0, excluded_by="R2", convert={223835: "frac_to_pct"},
      rationale="FUORI DAL POOL PER R2: 52,59% di copertura, sotto la soglia dell'80%."
                " Entrava per l'eccezione per le componenti degli score (denominatore del P/F), abolita il "
                "18 settembre 2026. Resta nell'estrazione; i valori registrati come "
                "frazione vengono riportati a percentuale."),

    # --------------------------------------------------------------- neurologico
    F(feature="gcs_min", domain="Neurological", concept="gcs",
      source="chartevents", itemids=[220739, 223900, 223901], agg="composite_min",
      unit="punteggio 3-15", coverage=99.82,
      score="SOFA, SAPS-II, APACHE II, OASIS, LODS", is_treatment=0,
      components={220739: (1.0, 4.0), 223900: (0.0, 5.0), 223901: (1.0, 6.0)},
      convert={223900: "ett_to_zero"}, unable_verbal_full=True,
      rationale="L'unica variabile presente in tutti gli score. Ricostruito come "
                "somma delle tre componenti allo STESSO charttime, poi minimo del "
                "totale: la somma dei minimi di componente, usata nella v1, "
                "poteva produrre un punteggio mai osservato in alcun istante. "
                "Verbale 'No Response-ETT' (paziente intubato, non valutabile): "
                "GCS posto a 15, convenzione di mimic-code (gcs.sql) che segue "
                "SAPS II (Le Gall et al. 1993). "
                "Confondente da dichiarare: in un paziente sedato misura la "
                "sedazione, ed e' la ragione per cui rass_min e' nel pool."),
    F(feature="rass_min", domain="Neurological", concept="rass",
      source="chartevents", itemids=[228096], agg="worst", direction="min",
      unit="punteggio -5..+4", valid=(-5.0, 4.0), coverage=89.23, score=None,
      is_treatment=1,
      rationale="Livello di sedazione. Rende interpretabile gcs_min separando il "
                "paziente sedato da quello con danno neurologico. Come i "
                "vasopressori e' in parte una decisione terapeutica: "
                "is_treatment = 1."),

    # ---------------------------------------------------------------- funzionale
    F(feature="braden_min", domain="Functional", concept="braden",
      source="chartevents", itemids=[224054, 224055, 224056, 224057, 224058, 224059],
      agg="composite_min", unit="punteggio 6-23", coverage=99.55, score=None,
      is_treatment=0,
      components={224054: (1.0, 4.0), 224055: (1.0, 4.0), 224056: (1.0, 4.0),
                  224057: (1.0, 4.0), 224058: (1.0, 4.0), 224059: (1.0, 3.0)},
      rationale="Punteggio infermieristico di rischio da decubito, somma di sei "
                "componenti. E' il proxy di mobilita', nutrizione e stato "
                "funzionale: l'unico asse che nessuna variabile della v1 tocca, "
                "con copertura del 99,55%. Valori bassi indicano rischio "
                "maggiore, quindi il valore peggiore e' il minimo."),

    F(feature="morse_max", domain="Functional", concept="morse",
      source="chartevents",
      itemids=[227341, 227342, 227343, 227344, 227345, 227346],
      agg="composite_max", direction="max", unit="punteggio 0-125", coverage=96.67,
      score=None, is_treatment=0, redundant_with="braden_min",
      components={227341: (0.0, 25.0), 227342: (0.0, 15.0), 227343: (0.0, 30.0),
                  227344: (0.0, 20.0), 227345: (0.0, 20.0), 227346: (0.0, 15.0)},
      rationale="Scala Morse di rischio di caduta, somma di sei componenti: storia "
                "di cadute nei tre mesi precedenti, presenza di piu' di una "
                "diagnosi, ausilio per la deambulazione, accesso venoso, andatura e "
                "stato mentale. Punteggi alti indicano rischio maggiore, quindi il "
                "valore peggiore e' il massimo. Misura autonomia e fragilita' "
                "PRECEDENTI al ricovero, dimensione che nessuna altra variabile del "
                "pool tocca: le voci di anamnesi che la esprimerebbero (Self ADL, "
                "storia di cadute, ausili) stanno fra il 42% e il 59% di copertura, "
                "mentre la Morse le riassume al 97%. Si sovrappone parzialmente a "
                "braden_min sulla mobilita': e' una ridondanza CLINICA, non "
                "algebrica, quindi resta come banco di prova del termine beta. "
                "Copertura CONFERMATA sull'estrazione: 96,67% su 72.339 stay, "
                "contro un limite superiore di 96,92% dato dal minimo fra le sei "
                "componenti prese singolarmente. Lo scarto di 0,25 punti misura i "
                "casi in cui non tutte e sei le voci compaiono allo stesso "
                "charttime: come per GCS e Braden, la scala e' compilata in blocco."),

    # -------------------------------------------------------------------- renale
    F(feature="creatinine_max", domain="Renal", concept="creatinine",
      source="labevents", itemids=[50912], agg="worst", direction="max",
      unit="mg/dL", valid=(0.1, 50.0), coverage=98.40,
      score="SOFA, APACHE II, KDIGO, LODS", is_treatment=0, valid_exclusive_min=True,
      rationale="Componente renale del SOFA e base della definizione KDIGO. "
                "Lenta e senza basale: nelle prime 24 ore puo' non essere ancora "
                "salita, e un valore alto in un nefropatico cronico non e' danno "
                "acuto."),
    F(feature="creatinine_min", domain="Renal", concept="creatinine",
      source="labevents", itemids=[50912], agg="worst", direction="min",
      unit="mg/dL", valid=(0.1, 50.0), coverage=98.40,
      score="APACHE II", is_treatment=0, valid_exclusive_min=True, second_tail=True,
      rationale="SECONDA CODA (R7): APACHE II assegna punti a entrambi gli estremi. Sotto 0,6 mg/dL la creatinina segnala "
                "massa muscolare ridotta, cioe' fragilita' e malnutrizione."),
    F(feature="bun_max", domain="Renal", concept="bun",
      source="labevents", itemids=[51006], agg="worst", direction="max",
      unit="mg/dL", valid=(0.0, 300.0), coverage=98.38,
      score="SAPS-II, APS-III, LODS", is_treatment=0,
      redundant_with="creatinine_max",
      rationale="Voce autonoma di SAPS-II accanto alla creatinina: il rapporto "
                "BUN/creatinina distingue l'ipoperfusione pre-renale dal danno "
                "intrinseco, e il BUN riflette anche il catabolismo."),
    F(feature="urine_output_24h", domain="Renal", concept="urine_output",
      source="outputevents",
      itemids=[226559, 226560, 226561, 226567, 226627, 226631, 227489],
      agg="sum", unit="mL", valid=(0.0, 20000.0), coverage=71.41,
      score="SOFA, SAPS-II, OASIS, KDIGO", is_treatment=0,
      in_pool=0, excluded_by="R2",
      rationale="FUORI DAL POOL PER R2 (soglia 80%), RESTA NELL'ESTRAZIONE. La "
                "soglia si valuta sul singolo itemid e nessuna via di raccolta "
                "la supera da sola: il catetere Foley (226559) copre il 71,41% "
                "degli stay, l'unione delle vie il 95,62%. Non si fanno unioni "
                "per far superare la soglia a un concetto. "
                "Secondo criterio renale di SOFA e KDIGO, voce diretta di SAPS-II "
                "e OASIS. Sommata e non mediata: la quantita' clinicamente "
                "significativa e' il volume prodotto in 24 ore. Missingness al "
                "contrario: richiede il catetere, quindi l'assenza segnala "
                "minore gravita'."),

    # ------------------------------------------------------------------- epatico
    F(feature="bilirubin_max", domain="Hepatic", concept="bilirubin",
      source="labevents", itemids=[50885], agg="worst", direction="max",
      unit="mg/dL", valid=(0.0, 80.0), coverage=45.20, score="SOFA, SAPS-II, LODS",
      is_treatment=0, in_pool=0, excluded_by="R2",
      rationale="FUORI DAL POOL PER R2: 45,20% di copertura, sotto la soglia dell'80%."
                " Entrava per l'eccezione per le componenti degli score (componente epatica del SOFA), "
                "abolita il 18 settembre 2026. Il dominio epatico resta quindi "
                "vuoto, come per ALT, AST e fosfatasi alcalina alla stessa "
                "copertura: e' un limite dichiarato dei dati, non una scelta."),

    # -------------------------------------------------------------- coagulazione
    F(feature="platelets_min", domain="Coagulation", concept="platelets",
      source="labevents", itemids=[51265], agg="worst", direction="min",
      unit="K/uL", valid=(0.0, 2000.0), coverage=97.92, score="SOFA, LODS, DIC",
      is_treatment=0,
      rationale="Componente coagulativa del SOFA e primo criterio dello score ISTH "
                "per la CID."),
    F(feature="inr_max", domain="Coagulation", concept="inr",
      source="labevents", itemids=[51237], agg="worst", direction="max",
      unit="rapporto", valid=(0.5, 20.0), coverage=84.23, score="LODS, DIC, MELD",
      is_treatment=0,
      rationale="Via estrinseca: coglie l'insufficienza sintetica epatica, a cui "
                "la conta piastrinica e' cieca. Confuso dal warfarin."),
    F(feature="pt_max", domain="Coagulation", concept="pt",
      source="labevents", itemids=[51274], agg="worst", direction="max",
      unit="sec", valid=(5.0, 150.0), coverage=84.23, score="LODS", is_treatment=0,
      in_pool=0, excluded_by="R6", derived_from="inr = (pt / pt_normale) ^ isi",
      rationale="FUORI DAL POOL PER R6, RESTA NELL'ESTRAZIONE. L'INR e' il tempo di "
                "protrombina standardizzato rispetto al reagente del laboratorio: "
                "stessa misura in scala diversa, copertura identica al centesimo. "
                "Si conserva l'INR perche' e' la rappresentazione standardizzata e "
                "la voce di LODS, DIC e MELD. Resta nell'estrazione ma non entra nel "
                "dataset di modellazione."),
    F(feature="ptt_max", domain="Coagulation", concept="ptt",
      source="labevents", itemids=[51275], agg="worst", direction="max",
      unit="sec", valid=(10.0, 200.0), coverage=83.54, score=None, is_treatment=0,
      pile_up_at=150.0,
      rationale="Via intrinseca. Confondente dominante da dichiarare: in terapia "
                "intensiva riflette spesso l'esposizione all'eparina piu' che una "
                "coagulopatia. Presenta un accumulo sul valore 150 s compatibile "
                "con un limite di refertazione, non dimostrabile dai dati."),

    # --------------------------------------------------------------- ematologico
    F(feature="hemoglobin_min", domain="Haematology", concept="hemoglobin",
      source="labevents", itemids=[51222], agg="worst", direction="min",
      unit="g/dL", valid=(2.0, 25.0), coverage=97.91, score=None,
      is_treatment=0, redundant_with="hematocrit_min",
      rationale="Soglia su cui si decide la trasfusione e grandezza con cui l'OMS "
                "definisce l'anemia. Con ematocrito e globuli rossi forma una "
                "ridondanza clinica (R6): nessuna formula lega le tre misure una "
                "volta esclusi MCV, MCH e MCHC. Non e' in APACHE II: una coda."),
    F(feature="hemoglobin_max", domain="Haematology", concept="hemoglobin",
      source="labevents", itemids=[51222], agg="worst", direction="max",
      unit="g/dL", valid=(2.0, 25.0), coverage=97.91, score=None,
      is_treatment=0, second_tail=True,
      in_pool=0, excluded_by="R7", same_concept_as="hemoglobin_min",
      rationale="FUORI DAL POOL PER R7, RESTA NELL'ESTRAZIONE. L'emoglobina non e' "
                "in APACHE II, quindi ha una sola coda. L'emoconcentrazione e' "
                "rappresentata da hematocrit_max, che APACHE II punisce."),
    F(feature="hematocrit_min", domain="Haematology", concept="hematocrit",
      source="labevents", itemids=[51221], agg="worst", direction="min",
      unit="%", valid=(5.0, 75.0), coverage=98.06, score="APACHE II", is_treatment=0,
      redundant_with="hemoglobin_min",
      rationale="Voce di APACHE II. Oltre all'anemia descrive l'emoconcentrazione "
                "(disidratazione, pancreatite) e la viscosita' del sangue. "
                "Ridondanza clinica con emoglobina e globuli rossi (R6)."),
    F(feature="hematocrit_max", domain="Haematology", concept="hematocrit",
      source="labevents", itemids=[51221], agg="worst", direction="max",
      unit="%", valid=(5.0, 75.0), coverage=98.06, score="APACHE II", is_treatment=0,
      second_tail=True,
      rationale="SECONDA CODA (R7): APACHE II assegna punti a entrambi gli estremi. L'ematocrito alto segnala emoconcentrazione "
                "o policitemia."),
    F(feature="rbc_min", domain="Haematology", concept="rbc",
      source="labevents", itemids=[51279], agg="worst", direction="min",
      unit="m/uL", valid=(0.5, 10.0), coverage=97.90, score=None, is_treatment=0,
      redundant_with="hemoglobin_min",
      rationale="Conta dei globuli rossi, misurata direttamente dall'analizzatore. "
                "Ridondanza clinica con emoglobina ed ematocrito (R6). Non e' in "
                "APACHE II: una coda, il minimo (anemia)."),
    F(feature="rdw_max", domain="Haematology", concept="rdw",
      source="labevents", itemids=[51277], agg="worst", direction="max",
      unit="%", valid=(5.0, 40.0), coverage=97.84, score=None, is_treatment=0,
      rationale="Non e' in nessuno score, ma e' riportata con notevole coerenza "
                "come predittore indipendente di mortalita' e durata della "
                "degenza. Esce da ogni emocromo. Da dichiarare: l'associazione e' "
                "robusta, il meccanismo e' discusso."),
    F(feature="wbc_max", domain="Haematology", concept="wbc",
      source="labevents", itemids=[51301], agg="worst", direction="max",
      unit="K/uL", valid=(0.0, 200.0), valid_exclusive_min=True, coverage=97.92,
      score="SAPS-II, APACHE II, SIRS, LODS", is_treatment=0,
      rationale="Voce di punteggio in entrambi gli score maggiori e criterio SIRS. "
                "Poco specifica: sale con corticosteroidi e stress chirurgico. Il "
                "massimo ignora la leucopenia, rappresentata da wbc_min."),
    F(feature="wbc_min", domain="Haematology", concept="wbc",
      source="labevents", itemids=[51301], agg="worst", direction="min",
      unit="K/uL", valid=(0.0, 200.0), valid_exclusive_min=True, coverage=97.92,
      score="SAPS-II, APACHE II, SIRS", is_treatment=0, second_tail=True,
      rationale="SECONDA CODA (R7): APACHE II assegna punti a entrambi gli estremi. La leucopenia (sotto 3 K/uL) e' criterio "
                "SIRS ed e' prognosticamente peggiore della leucocitosi."),

    # ----------------------------------------------------------------- metabolico
    F(feature="sodium_min", domain="Metabolic", concept="sodium",
      source="labevents", itemids=[50983], agg="worst", direction="min",
      unit="mEq/L", valid=(90.0, 200.0), coverage=98.42, score="SAPS-II, APACHE II",
      is_treatment=0,
      rationale="Voce di punteggio in entrambi. In terapia intensiva l'iponatriemia "
                "e' nettamente piu' comune e piu' prognostica dell'ipernatriemia."),
    F(feature="sodium_max", domain="Metabolic", concept="sodium",
      source="labevents", itemids=[50983], agg="worst", direction="max",
      unit="mEq/L", valid=(90.0, 200.0), coverage=98.42, score="SAPS-II, APACHE II",
      is_treatment=0, second_tail=True,
      rationale="SECONDA CODA (R7): APACHE II assegna punti a entrambi gli estremi. La correzione dell'ipernatriemia "
                "richiede giorni."),
    F(feature="potassium_max", domain="Metabolic", concept="potassium",
      source="labevents", itemids=[50971], agg="worst", direction="max",
      unit="mEq/L", valid=(1.0, 12.0), coverage=98.37, score="SAPS-II, APACHE II",
      is_treatment=0,
      rationale="Voce di punteggio in entrambi. L'iperkaliemia e' immediatamente "
                "aritmogena ed e' il principale innesco metabolico della dialisi "
                "urgente."),
    F(feature="potassium_min", domain="Metabolic", concept="potassium",
      source="labevents", itemids=[50971], agg="worst", direction="min",
      unit="mEq/L", valid=(1.0, 12.0), coverage=98.37, score="SAPS-II, APACHE II",
      is_treatment=0, second_tail=True,
      rationale="SECONDA CODA (R7): APACHE II assegna punti a entrambi gli estremi. L'ipokaliemia e' aritmogena quanto "
                "l'iperkaliemia ed e' punita anche da SAPS II sotto 3 mEq/L."),
    F(feature="chloride_max", domain="Metabolic", concept="chloride",
      source="labevents", itemids=[50902], agg="worst", direction="max",
      unit="mEq/L", valid=(50.0, 160.0), coverage=98.42, score=None, is_treatment=0,
      rationale="L'ipercloremia e' in larga parte iatrogena, prodotta dalla "
                "rianimazione con fisiologica: marcatore indiretto del volume "
                "ricevuto. Ora che fluid_input_24h misura il volume direttamente, "
                "e' fra le prime che ci si aspetta di veder cadere."),
    F(feature="bicarbonate_min", domain="Metabolic", concept="bicarbonate",
      source="labevents", itemids=[50882], agg="worst", direction="min",
      unit="mEq/L", valid=(5.0, 60.0), coverage=98.38, score="SAPS-II", is_treatment=0,
      rationale="Voce diretta di SAPS-II. Misura l'acidosi metabolica sul pannello "
                "chimico di routine, con copertura molto piu' alta dell'emogas."),
    F(feature="glucose_max", domain="Metabolic", concept="glucose",
      source="labevents", itemids=[50931], agg="worst", direction="max",
      unit="mg/dL", valid=(10.0, 2000.0), coverage=98.01, score="APS-III",
      is_treatment=0,
      rationale="Voce aggiunta da APACHE III: l'iperglicemia da stress e' "
                "proporzionale all'intensita' della risposta neuroendocrina."),
    F(feature="calcium_min", domain="Metabolic", concept="calcium_total",
      source="labevents", itemids=[50893], agg="worst", direction="min",
      unit="mg/dL", valid=(2.0, 20.0), coverage=90.85, score=None, is_treatment=0,
      rationale="L'ipocalcemia accompagna sepsi, pancreatite e trasfusione massiva "
                "e compromette contrattilita' e tono vascolare. Confondente "
                "dichiarato: il calcio totale dipende dall'albumina. Lo ionizzato "
                "(50808) sarebbe corretto ma copre il 40,80% e non e' voce di "
                "alcuno score."),
    F(feature="magnesium_max", domain="Metabolic", concept="magnesium",
      source="labevents", itemids=[50960], agg="worst", direction="max",
      unit="mg/dL", valid=(0.2, 15.0), coverage=95.29, score=None, is_treatment=0,
      rationale="La piu' debole del pool. In terapia intensiva il magnesio e' quasi "
                "sempre supplementato per protocollo, quindi il valore riflette la "
                "pratica del reparto piu' dello stato del paziente. Resta perche' "
                "scartarla e' compito della feature selection."),
    F(feature="phosphate_min", domain="Metabolic", concept="phosphate",
      source="labevents", itemids=[50970], agg="worst", direction="min",
      unit="mg/dL", valid=(0.2, 25.0), coverage=91.66, score=None, is_treatment=0,
      second_tail=True, in_pool=0, excluded_by="R7", same_concept_as="phosphate_max",
      rationale="FUORI DAL POOL PER R7, RESTA NELL'ESTRAZIONE. Il fosforo non e' "
                "in APACHE II, quindi riceve una sola coda, la direzione "
                "dichiarata nel dizionario (massimo). Nota clinica: "
                "l'ipofosfatemia e' causa riconosciuta di fallito svezzamento."),
    F(feature="phosphate_max", domain="Metabolic", concept="phosphate",
      source="labevents", itemids=[50970], agg="worst", direction="max",
      unit="mg/dL", valid=(0.2, 25.0), coverage=91.66, score=None, is_treatment=0,
      rationale="Sale con insufficienza renale e lisi cellulare."),

    # -------------------------------------------------------------------- emogas
    F(feature="ph_min", domain="Blood gas", concept="ph",
      source="labevents", itemids=[50820], agg="worst", direction="min",
      unit="pH", valid=(6.5, 8.0), coverage=62.10, score="APACHE II, APS-III",
      is_treatment=0, redundant_with="bicarbonate_min",
      in_pool=0, excluded_by="R2",
      rationale="FUORI DAL POOL PER R2: 62,10% di copertura, sotto la soglia dell'80%. Resta nell'estrazione. "
                "Voce diretta di APACHE II. E' il risultato netto di ogni disturbo "
                "acido-base: l'acidemia grave e' cio' che minaccia il paziente."),
    F(feature="pco2_max", domain="Blood gas", concept="pco2",
      source="labevents", itemids=[50818], agg="worst", direction="max",
      unit="mmHg", valid=(5.0, 200.0), coverage=60.11, score="APS-III", is_treatment=0,
      in_pool=0, excluded_by="R2",
      rationale="FUORI DAL POOL PER R2: 60,11% di copertura, sotto la soglia dell'80%. Resta nell'estrazione. "
                "APACHE III sostituisce il solo pH con una griglia pH x pCO2: "
                "separa l'origine respiratoria da quella metabolica dell'acidosi."),
    F(feature="pao2_min", domain="Blood gas", concept="pao2",
      source="labevents", itemids=[50821], agg="worst", direction="min",
      unit="mmHg", valid=(20.0, 700.0), coverage=60.12,
      score="SOFA, SAPS-II, APACHE II", is_treatment=0,
      in_pool=0, excluded_by="R2",
      rationale="FUORI DAL POOL PER R2: 60,12% di copertura, sotto la soglia dell'80%. Resta nell'estrazione. "
                "Numeratore del rapporto PaO2/FiO2. Non e' ridondante con la "
                "saturazione: la pulsossimetria satura vicino al 100% ed e' cieca "
                "proprio dove il P/F discrimina."),
    F(feature="temp_max", domain="Thermoregulation", concept="temp",
      source="chartevents", itemids=[223761, 223762], agg="worst", direction="max",
      unit="degC", valid=(10.0, 50.0), coverage=97.21,
      score="SAPS-II, APACHE II, OASIS, SIRS", is_treatment=0,
      convert={223761: "f_to_c"},
      rationale="Voce di punteggio in tutti gli score e criterio SIRS sopra i 38. "
                "I valori Fahrenheit sono convertiti prima del filtro."),
    F(feature="temp_min", domain="Thermoregulation", concept="temp",
      source="chartevents", itemids=[223761, 223762], agg="worst", direction="min",
      unit="degC", valid=(10.0, 50.0), coverage=97.21,
      score="SAPS-II, APACHE II, OASIS, SIRS", is_treatment=0, second_tail=True,
      convert={223761: "f_to_c"},
      rationale="SECONDA CODA (R7): APACHE II assegna punti a entrambi gli estremi. L'ipotermia e' criterio SIRS sotto i 36 ed e' "
                "prognosticamente peggiore della febbre. La v1 la ignorava per "
                "ragioni di copertura, non cliniche."),

    # --------------------------------------------------------------- trattamenti
    F(feature="vasopressor_any", domain="Treatment", concept="vasopressor",
      source="inputevents", itemids=[], agg="any", unit="0/1", coverage=None,
      score="SOFA, Sepsis-3", is_treatment=1,
      rationale="I livelli 2, 3 e 4 della componente cardiovascolare del SOFA sono "
                "definiti esattamente su questi farmaci. Nota al prediction time, "
                "quindi non e' leakage formale, ma descrive cio' che il clinico ha "
                "gia' concluso sul paziente."),
    F(feature="vent_invasive_any", domain="Treatment", concept="vent_invasive",
      source="procedureevents", itemids=[225792], agg="any", unit="0/1",
      coverage=None, score="SOFA, SAPS-II, OASIS", is_treatment=1,
      rationale="Voce diretta di OASIS. Il singolo predittore piu' forte di "
                "degenza oltre le 72 ore, perche' lo svezzamento richiede giorni."),
    F(feature="vent_noninvasive_any", domain="Treatment", concept="vent_noninvasive",
      source="procedureevents", itemids=[225794], agg="any", unit="0/1",
      coverage=None, score="SOFA", is_treatment=1,
      rationale="Il livello intermedio di supporto. Documentazione incoerente: uno "
                "zero puo' significare assenza di NIV o assenza di registrazione."),
    F(feature="fluid_input_24h", domain="Treatment", concept="fluid_input",
      source="inputevents", itemids=[], agg="sum", unit="mL", valid=(0.0, 50000.0),
      coverage=None, score=None, is_treatment=1,
      rationale="Letto contro urine_output_24h ricostruisce il bilancio idrico. Di "
                "ogni infusione si conta solo la porzione dentro la finestra, "
                "calcolata sulla durata della riga: inputevents apre una riga nuova "
                "a ogni cambio di velocita', quindi il volume in finestra non "
                "dipende da quando l'infusione termina."),
]


def validate() -> None:
    """Controlli che devono valere sulla specifica stessa."""
    names = [f["feature"] for f in FEATURES]
    assert len(names) == len(set(names)), "nomi di feature duplicati"

    for f in FEATURES:
        assert f.get("rationale"), f"{f['feature']}: rationale mancante"
        assert not f.get("exception"), f"{f['feature']}: le eccezioni sono abolite"
        cov = f.get("coverage")
        if f.get("in_pool", 1) == 1 and cov is not None and f["domain"] != "Context":
            assert cov >= R2_THRESHOLD, (
                f"{f['feature']}: copertura {cov}% sotto la soglia R2 ma nel pool"
            )

    for f in FEATURES:
        target = f.get("redundant_with")
        if target:
            assert target in names, f"{f['feature']}: redundant_with punta a {target}"

    # Ogni colonna fuori dal pool dichiara la regola che la esclude, e la
    # regola deve essere vera per quella colonna.
    for f in FEATURES:
        if f.get("derived_from"):
            assert f.get("in_pool", 1) == 0, (
                f"{f['feature']}: derivata da altro nel pool ma ancora candidata"
            )
        if f.get("in_pool", 1) == 0:
            rule = f.get("excluded_by")
            assert rule in ("R2", "R6", "R7"), (
                f"{f['feature']}: fuori dal pool senza regola dichiarata"
            )
            if rule == "R6":
                assert f.get("derived_from"), f"{f['feature']}: R6 senza derivazione"
            if rule == "R7":
                assert f.get("same_concept_as") in names, (
                    f"{f['feature']}: R7 senza la feature che rappresenta il concetto"
                )
            if rule == "R2":
                assert f.get("coverage") is not None and f["coverage"] < R2_THRESHOLD, (
                    f"{f['feature']}: esclusa per R2 ma sopra soglia"
                )

    n_pool = sum(1 for f in FEATURES if f.get("in_pool", 1) == 1)
    print(f"specifica valida: {n_pool} feature nel pool, "
          f"{len(FEATURES)} colonne estratte")


def summary() -> None:
    from collections import Counter
    pool = [f for f in FEATURES if f.get("in_pool", 1) == 1]
    extra = [f for f in FEATURES if f.get("in_pool", 1) == 0]
    dom = Counter(f["domain"] for f in pool)
    print(f"\n{len(pool)} feature nel pool su {len(dom)} domini")
    for d, n in dom.most_common():
        print(f"  {d:<18} {n}")
    exc = [f["feature"] for f in pool if f.get("exception")]
    pool_names = {f["feature"] for f in pool}
    red = [f for f in pool if f.get("redundant_with") in pool_names]
    tre = [f["feature"] for f in pool if f.get("is_treatment")]
    tail = [f["feature"] for f in pool if f.get("second_tail")]
    print(f"  ridondanze CLINICHE tenute (R6):   {len(red)}")
    for f in red:
        print(f"      {f['feature']:<18} <-> {f['redundant_with']}")
    print(f"  trattamenti (is_treatment = 1):    {len(tre)}  {', '.join(tre)}")
    print(f"  seconde code:                      {len(tail)}  {', '.join(tail)}")
    print(f"\n  pool physiology-only: {len(pool) - len(tre)} feature")
    print(f"\n  estratte ma fuori dal pool: {len(extra)}")
    for f in extra:
        print(f"      {f['feature']:<18} {f['excluded_by']}")


def write_spec(path: Path) -> None:
    cols = ["feature_index", "feature", "domain", "clinical_concept", "source_table",
            "itemids", "aggregation", "direction", "unit", "valid_min", "valid_max",
            "coverage_pct", "score", "in_pool", "is_treatment", "excluded_by",
            "redundant_with", "derived_from", "same_concept_as", "second_tail", "pile_up_at",
            "rationale"]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        for i, f in enumerate(FEATURES, start=1):
            valid = f.get("valid", (None, None))
            w.writerow({
                "feature_index": i,
                "feature": f["feature"],
                "domain": f["domain"],
                "clinical_concept": f["concept"],
                "source_table": f["source"],
                "itemids": " ".join(str(x) for x in f.get("itemids", [])),
                "aggregation": f["agg"],
                "direction": f.get("direction") or "",
                "unit": f["unit"],
                "valid_min": valid[0] if valid[0] is not None else "",
                "valid_max": valid[1] if valid[1] is not None else "",
                "coverage_pct": f.get("coverage") if f.get("coverage") is not None else "",
                "score": f.get("score") or "",
                "in_pool": f.get("in_pool", 1),
                "is_treatment": f.get("is_treatment", 0),
                "excluded_by": f.get("excluded_by") or "",
                "redundant_with": f.get("redundant_with") or "",
                "derived_from": f.get("derived_from") or "",
                "same_concept_as": f.get("same_concept_as") or "",
                "second_tail": 1 if f.get("second_tail") else 0,
                "pile_up_at": f.get("pile_up_at", ""),
                "rationale": f["rationale"],
            })
    print(f"scritto {path}")


# ---------------------------------------------------------------------------
# GENERAZIONE DELLA SQL
#
# La SQL non e' scritta a mano: e' derivata da FEATURES, cosi' che dizionario
# ed estrazione non possano divergere. Ogni modifica si fa nella specifica e la
# SQL si rigenera.
#
# Lo staging e' indicizzato per CONCETTO, non per feature, perche' temperatura,
# sodio e fosforo producono due feature dallo stesso concetto: estrarre due
# volte le stesse righe sarebbe uno spreco e una fonte di divergenza.
# ---------------------------------------------------------------------------

VASOPRESSORS = {
    221906: "norepinephrine", 221289: "epinephrine", 221662: "dopamine",
    221653: "dobutamine", 221749: "phenylephrine", 222315: "vasopressin",
}

CONVERSIONS = {
    "lbs_to_kg":   "ce.valuenum * 0.45359237",
    "f_to_c":      "(ce.valuenum - 32) * 5.0 / 9.0",
    "frac_to_pct": "IF(ce.valuenum <= 1, ce.valuenum * 100, ce.valuenum)",
    # Verbale non valutabile per intubazione: 0, come in mimic-code (gcs.sql).
    "ett_to_zero": "IF(ce.value = 'No Response-ETT', 0, ce.valuenum)",
}

HEADER = ("-- Generata da src/build_feature_spec.py. Non modificare a mano:\n"
          "-- cambiare la specifica nello script e rigenerare.\n")


def _by_source(source, agg=None):
    out = []
    for f in FEATURES:
        if f["source"] != source:
            continue
        if agg and f["agg"] != agg:
            continue
        out.append(f)
    return out


def _concepts(source, agg):
    """Un concetto per volta, deduplicato: temp_min e temp_max ne condividono uno."""
    seen, out = set(), []
    for f in _by_source(source, agg):
        if f["concept"] in seen:
            continue
        seen.add(f["concept"])
        out.append(f)
    return out


def sql_chart_staging():
    simple = _concepts("chartevents", "worst")
    comp = [f for f in _concepts("chartevents", "composite_min")
            + _concepts("chartevents", "composite_max")]

    case_lines, filt_lines, all_ids = [], [], []
    for f in simple:
        ids = ", ".join(str(i) for i in f["itemids"])
        all_ids += f["itemids"]
        case_lines.append(f"      WHEN ce.itemid IN ({ids}) THEN '{f['concept']}'")
        lo, hi = f["valid"]
        op = ">" if f.get("valid_exclusive_min") else ">="
        filt_lines.append(
            f"      (concept = '{f['concept']}' AND value {op} {lo} AND value <= {hi})")
    for f in comp:
        for iid, (lo, hi) in f["components"].items():
            all_ids.append(iid)
            case_lines.append(f"      WHEN ce.itemid = {iid} THEN '{f['concept']}'")
            filt_lines.append(
                f"      (concept = '{f['concept']}' AND itemid = {iid} "
                f"AND value >= {lo} AND value <= {hi})")

    conv = []
    for f in simple + comp:
        for iid, kind in (f.get("convert") or {}).items():
            conv.append(f"      WHEN ce.itemid = {iid} THEN {CONVERSIONS[kind]}")
    conv_sql = "\n".join(conv) if conv else ""

    body = f"""{HEADER}
-- Una sola scansione di chartevents: tutti gli itemid insieme, ristretti alla
-- coorte e alla finestra. Conversione di unita' e filtro di plausibilita' qui,
-- cosi' l'aggregazione non vede mai un valore implausibile.
--
-- itemid resta in colonna perche' i punteggi compositi (GCS, Braden) devono
-- poter distinguere le componenti al momento della ricostruzione.

CREATE OR REPLACE TABLE `{DATASET}.chart_staging_24h` AS
SELECT stay_id, concept, itemid, charttime, value
FROM (
  SELECT
    ce.stay_id,
    CASE
{chr(10).join(case_lines)}
    END AS concept,
    ce.itemid,
    CAST(ce.charttime AS DATETIME) AS charttime,
    CASE
{conv_sql}
      ELSE ce.valuenum
    END AS value
  FROM {ICU}.chartevents` AS ce
  INNER JOIN {COHORT} AS co ON ce.stay_id = co.stay_id
  WHERE ce.itemid IN ({", ".join(str(i) for i in sorted(set(all_ids)))})
    AND ce.valuenum IS NOT NULL
    AND CAST(ce.charttime AS DATETIME) >= CAST(co.intime AS DATETIME)
    AND CAST(ce.charttime AS DATETIME) <
        DATETIME_ADD(CAST(co.intime AS DATETIME), INTERVAL 24 HOUR)
)
WHERE concept IS NOT NULL
  AND (
{(chr(10) + "      OR" + chr(10)).join(filt_lines)}
  );
"""
    return body


def sql_lab_staging():
    labs = _concepts("labevents", "worst")
    case_lines, filt_lines, ids = [], [], []
    for f in labs:
        iid = f["itemids"][0]
        ids.append(iid)
        case_lines.append(f"      WHEN le.itemid = {iid} THEN '{f['concept']}'")
        lo, hi = f["valid"]
        op = ">" if f.get("valid_exclusive_min") else ">="
        filt_lines.append(
            f"      (concept = '{f['concept']}' AND value {op} {lo} AND value <= {hi})")

    return f"""{HEADER}
-- labevents non possiede stay_id: il collegamento passa da hadm_id piu' la
-- stessa finestra, quindi un esame eseguito prima dell'ingresso in ICU o dopo
-- il prediction time viene escluso anche dentro lo stesso ricovero.
--
-- Sorgente unica: la trascrizione degli stessi esami in chartevents aggiunge
-- fra 0,15 e 0,65 punti di copertura (sql/01b_source_overlap.sql), quindi non
-- viene usata e non si mescolano due dosaggi con scale potenzialmente diverse.

CREATE OR REPLACE TABLE `{DATASET}.lab_staging_24h` AS
SELECT stay_id, concept, charttime, value
FROM (
  SELECT
    co.stay_id,
    CASE
{chr(10).join(case_lines)}
    END AS concept,
    CAST(le.charttime AS DATETIME) AS charttime,
    le.valuenum AS value
  FROM {HOSP}.labevents` AS le
  INNER JOIN {COHORT} AS co ON le.hadm_id = co.hadm_id
  WHERE le.itemid IN ({", ".join(str(i) for i in sorted(set(ids)))})
    AND le.valuenum IS NOT NULL
    AND CAST(le.charttime AS DATETIME) >= CAST(co.intime AS DATETIME)
    AND CAST(le.charttime AS DATETIME) <
        DATETIME_ADD(CAST(co.intime AS DATETIME), INTERVAL 24 HOUR)
)
WHERE concept IS NOT NULL
  AND (
{(chr(10) + "      OR" + chr(10)).join(filt_lines)}
  );
"""


def sql_treatment_output():
    urine = next(f for f in FEATURES if f["feature"] == "urine_output_24h")
    uids = ", ".join(str(i) for i in urine["itemids"])
    vids = ", ".join(str(i) for i in sorted(VASOPRESSORS))
    return f"""{HEADER}
-- Trattamenti e bilanci. Non sono misure del paziente ma decisioni del
-- clinico, registrate dentro la finestra e quindi note al prediction time.

CREATE OR REPLACE TABLE `{DATASET}.treatment_output_24h` AS

WITH cohort AS (
  SELECT stay_id,
         CAST(intime AS DATETIME) AS intime,
         DATETIME_ADD(CAST(intime AS DATETIME), INTERVAL 24 HOUR) AS pred_time
  FROM {COHORT}
),

-- Vasopressori e inotropi: gli stessi farmaci su cui e' definita la componente
-- cardiovascolare del SOFA ai livelli 2, 3 e 4.
vaso AS (
  SELECT DISTINCT ie.stay_id
  FROM {ICU}.inputevents` AS ie
  INNER JOIN cohort AS co ON ie.stay_id = co.stay_id
  WHERE ie.itemid IN ({vids})
    AND ie.amount > 0
    AND CAST(ie.starttime AS DATETIME) <  co.pred_time
    AND CAST(ie.endtime   AS DATETIME) >= co.intime
),

vent_inv AS (
  SELECT DISTINCT pe.stay_id
  FROM {ICU}.procedureevents` AS pe
  INNER JOIN cohort AS co ON pe.stay_id = co.stay_id
  WHERE pe.itemid = 225792
    AND CAST(pe.starttime AS DATETIME) <  co.pred_time
    AND CAST(pe.endtime   AS DATETIME) >= co.intime
),

vent_niv AS (
  SELECT DISTINCT pe.stay_id
  FROM {ICU}.procedureevents` AS pe
  INNER JOIN cohort AS co ON pe.stay_id = co.stay_id
  WHERE pe.itemid = 225794
    AND CAST(pe.starttime AS DATETIME) <  co.pred_time
    AND CAST(pe.endtime   AS DATETIME) >= co.intime
),

-- Di ogni infusione si conta SOLO la porzione che cade dentro la finestra.
-- inputevents apre una riga nuova a ogni cambio di velocita', quindi dentro
-- una riga la velocita' e' costante per costruzione e il volume in finestra
-- non dipende da quando l'infusione termina. Due righe a 100 mL/h iniziate
-- all'ora 23, una sospesa all'ora 25 e una all'ora 40, contribuiscono
-- entrambe 100 mL: e' questa invarianza a rendere il taglio corretto.
--
-- endtime = intime  -> dentro la finestra, confronto inclusivo, contribuisce 0
-- endtime < starttime -> riga corrotta, esclusa: contarla per intero sarebbe
--                        l'opposto di conservativo
fluid AS (
  SELECT
    ie.stay_id,
    SUM(
      ie.amount * SAFE_DIVIDE(
        DATETIME_DIFF(
          LEAST(CAST(ie.endtime AS DATETIME), co.pred_time),
          GREATEST(CAST(ie.starttime AS DATETIME), co.intime),
          SECOND),
        NULLIF(DATETIME_DIFF(CAST(ie.endtime AS DATETIME),
                             CAST(ie.starttime AS DATETIME), SECOND), 0))
    ) AS fluid_ml
  FROM {ICU}.inputevents` AS ie
  INNER JOIN cohort AS co ON ie.stay_id = co.stay_id
  WHERE LOWER(ie.amountuom) = 'ml'
    AND ie.amount > 0
    AND CAST(ie.endtime AS DATETIME) >= CAST(ie.starttime AS DATETIME)
    AND CAST(ie.starttime AS DATETIME) <  co.pred_time
    AND CAST(ie.endtime   AS DATETIME) >= co.intime
  GROUP BY ie.stay_id
),

-- Diuresi: sommata e non mediata, perche' la quantita' clinicamente
-- significativa e' il volume prodotto in 24 ore.
urine AS (
  SELECT oe.stay_id, SUM(oe.value) AS urine_ml
  FROM {ICU}.outputevents` AS oe
  INNER JOIN cohort AS co ON oe.stay_id = co.stay_id
  WHERE oe.itemid IN ({uids})
    AND oe.value IS NOT NULL
    AND oe.value >= 0
    AND CAST(oe.charttime AS DATETIME) >= co.intime
    AND CAST(oe.charttime AS DATETIME) <  co.pred_time
  GROUP BY oe.stay_id
)

SELECT
  co.stay_id,
  IF(v.stay_id  IS NULL, 0, 1) AS vasopressor_any,
  IF(vi.stay_id IS NULL, 0, 1) AS vent_invasive_any,
  IF(vn.stay_id IS NULL, 0, 1) AS vent_noninvasive_any,
  IF(f.fluid_ml BETWEEN 0 AND 50000, f.fluid_ml, NULL)  AS fluid_input_24h,
  IF(u.urine_ml BETWEEN 0 AND 20000, u.urine_ml, NULL)  AS urine_output_24h
FROM cohort AS co
LEFT JOIN vaso     AS v  USING (stay_id)
LEFT JOIN vent_inv AS vi USING (stay_id)
LEFT JOIN vent_niv AS vn USING (stay_id)
LEFT JOIN fluid    AS f  USING (stay_id)
LEFT JOIN urine    AS u  USING (stay_id);
"""


def sql_assemble():
    chart_worst = [f for f in _by_source("chartevents", "worst")]
    lab_worst = [f for f in _by_source("labevents", "worst")]
    comps = [f for f in _concepts("chartevents", "composite_min")
             + _concepts("chartevents", "composite_max")]

    def agg_cols(feats, table):
        out = []
        for f in feats:
            fn = "MIN" if f["direction"] == "min" else "MAX"
            out.append(
                f"  {fn}(IF(s.concept = '{f['concept']}', s.value, NULL)) "
                f"AS {f['feature']}")
        return out

    comp_ctes, comp_joins, comp_cols = [], [], []
    for f in comps:
        n = len(f["components"])
        fn = "MAX" if f["agg"] == "composite_max" else "MIN"
        peggio = "massimo" if fn == "MAX" else "minimo"
        total = "SUM(value)"
        if f.get("unable_verbal_full"):
            # mimic-code: verbale 0 (intubato) -> punteggio pieno, 15.
            total = "IF(COUNTIF(itemid = 223900 AND value = 0) > 0, 15, SUM(value))"
        comp_ctes.append(f"""
-- {f['feature']}: il punteggio si ricostruisce sommando le componenti allo
-- STESSO charttime e solo se ci sono TUTTE ({n} su {n}); poi si prende il
-- {peggio} del totale sulla finestra. Sommare i valori peggiori di ciascuna
-- componente, presi in istanti diversi, produrrebbe un punteggio che nessun
-- momento della degenza ha mai avuto.
{f['concept']}_score AS (
  SELECT stay_id, {fn}(total) AS {f['feature']}
  FROM (
    SELECT stay_id, charttime, {total} AS total
    FROM `{DATASET}.chart_staging_24h`
    WHERE concept = '{f['concept']}'
    GROUP BY stay_id, charttime
    HAVING COUNT(DISTINCT itemid) = {n}
  )
  GROUP BY stay_id
)""")
        comp_joins.append(
            f"LEFT JOIN {f['concept']}_score AS {f['concept']}_s USING (stay_id)")
        comp_cols.append(f"  {f['concept']}_s.{f['feature']}")

    return f"""{HEADER}
-- Assemblaggio: una riga per ICU stay, una colonna per feature.
--
-- I filtri di plausibilita' sono gia' stati applicati in staging e non vengono
-- ripetuti: stringere una soglia significa quindi rieseguire solo questo passo
-- e i due di staging restano validi.
--
-- I valori mancanti restano NULL: nessuna imputazione qui. Mediane, scaling e
-- quantita' data-driven del QUBO si stimano dopo lo split, sul solo training.

CREATE OR REPLACE TABLE `{DATASET}.icu_features_v5` AS

-- first_careunit non e' nella coorte congelata, che contiene solo chiavi,
-- timestamp e target: viene da icustays con un join sullo stay. Le colonne
-- che definiscono l'esito o la finestra (los, outtime) non vengono selezionate
-- e non possono quindi raggiungere il dataset.
WITH cohort AS (
  SELECT co.stay_id, co.subject_id, co.hadm_id, co.target,
         CAST(co.intime AS DATETIME) AS intime,
         icu.first_careunit
  FROM {COHORT} AS co
  INNER JOIN {ICU}.icustays` AS icu ON icu.stay_id = co.stay_id
),

chart_agg AS (
  SELECT s.stay_id,
{("," + chr(10)).join(agg_cols(chart_worst, "chart"))}
  FROM `{DATASET}.chart_staging_24h` AS s
  GROUP BY s.stay_id
),

lab_agg AS (
  SELECT s.stay_id,
{("," + chr(10)).join(agg_cols(lab_worst, "lab"))}
  FROM `{DATASET}.lab_staging_24h` AS s
  GROUP BY s.stay_id
),
{",".join(comp_ctes)},

-- Feature statiche: nessuna legge dati posteriori al prediction time.
static AS (
  SELECT
    co.stay_id,
    -- Censurata a 91: MIMIC porta a 91 ogni eta' superiore a 89, e la somma
    -- con l'offset dell'anno la faceva salire fino a 103.
    LEAST(pa.anchor_age + (EXTRACT(YEAR FROM co.intime) - pa.anchor_year), 91) AS age,
    IF(pa.gender = 'M', 1, 0) AS gender_m,
    IF(ad.admission_type IN ('ELECTIVE', 'SURGICAL SAME DAY ADMISSION'), 0, 1)
      AS admission_urgent,
    IF(REGEXP_CONTAINS(co.first_careunit, r'(?i)surg|SICU|PACU'), 1, 0)
      AS careunit_surgical,
    IF(REGEXP_CONTAINS(co.first_careunit, r'(?i)cardiac|coronary|CVICU|CCU'), 1, 0)
      AS careunit_cardiac,
    (SELECT COUNT(*)
       FROM {ICU}.icustays` AS pr
      WHERE pr.subject_id = co.subject_id
        AND CAST(pr.intime AS DATETIME) < co.intime) AS n_prior_icu_stays,
    -- Negativa entro un'ora diventa 0 (arrotondamento fra i timestamp del
    -- pronto soccorso e dell'ICU); oltre l'ora diventa NULL, perche' e' una
    -- vera inversione e uno zero inventato sarebbe peggio di un dato assente.
    CASE
      WHEN DATETIME_DIFF(co.intime, CAST(ad.admittime AS DATETIME), MINUTE) >= 0
        THEN DATETIME_DIFF(co.intime, CAST(ad.admittime AS DATETIME), MINUTE) / 60.0
      WHEN DATETIME_DIFF(co.intime, CAST(ad.admittime AS DATETIME), MINUTE) >= -60
        THEN 0.0
      ELSE NULL
    END AS pre_icu_hours
  FROM cohort AS co
  INNER JOIN {HOSP}.patients`   AS pa ON pa.subject_id = co.subject_id
  INNER JOIN {HOSP}.admissions` AS ad ON ad.hadm_id   = co.hadm_id
)

SELECT
  co.subject_id, co.hadm_id, co.stay_id, co.target,
  st.admission_urgent, st.age, st.careunit_cardiac, st.careunit_surgical,
  st.gender_m, st.n_prior_icu_stays, st.pre_icu_hours,
  ch.* EXCEPT (stay_id),
  la.* EXCEPT (stay_id),
{("," + chr(10)).join(comp_cols)},
  tr.vasopressor_any, tr.vent_invasive_any, tr.vent_noninvasive_any,
  tr.fluid_input_24h, tr.urine_output_24h
FROM cohort AS co
LEFT JOIN static    AS st USING (stay_id)
LEFT JOIN chart_agg AS ch USING (stay_id)
LEFT JOIN lab_agg   AS la USING (stay_id)
{chr(10).join(comp_joins)}
LEFT JOIN `{DATASET}.treatment_output_24h` AS tr USING (stay_id);
"""


def sql_validate():
    """Controlli che devono passare sul dataset finale.

    Non e' una query descrittiva: ogni riga ha un valore atteso e una colonna
    `esito`. Se una riga dice FALLITO, il dataset non va usato.
    """
    pool = [f for f in FEATURES if f.get("in_pool", 1) == 1]
    measured = [f for f in FEATURES
                if f["agg"] in ("worst", "sum", "composite_min", "composite_max")]

    cov_rows = []
    for f in FEATURES:
        cov_rows.append(
            f"  SELECT '{f['feature']}' AS feature, '{f['domain']}' AS dominio, "
            f"{f.get('coverage') if f.get('coverage') is not None else 'NULL'} AS attesa_pct, "
            f"COUNTIF({f['feature']} IS NOT NULL) AS n_presenti, "
            f"ROUND(100.0 * COUNTIF({f['feature']} IS NOT NULL) / COUNT(*), 2) AS copertura_pct "
            f"FROM t")

    range_rows = []
    for f in measured:
        v = f.get("valid")
        if not v:
            continue
        lo, hi = v
        range_rows.append(
            f"  SELECT '{f['feature']}' AS feature, {lo} AS minimo_ammesso, "
            f"{hi} AS massimo_ammesso, "
            f"COUNTIF({f['feature']} < {lo} OR {f['feature']} > {hi}) AS fuori_intervallo, "
            f"ROUND(MIN({f['feature']}), 3) AS osservato_min, "
            f"ROUND(MAX({f['feature']}), 3) AS osservato_max FROM t")
    for f in measured:
        if f["agg"] in ("composite_min", "composite_max"):
            lo = sum(c[0] for c in f["components"].values())
            hi = sum(c[1] for c in f["components"].values())
            range_rows.append(
                f"  SELECT '{f['feature']}', {lo}, {hi}, "
                f"COUNTIF({f['feature']} < {lo} OR {f['feature']} > {hi}), "
                f"ROUND(MIN({f['feature']}), 3), ROUND(MAX({f['feature']}), 3) FROM t")

    leak = ["los", "outtime", "intime", "dischtime", "deathtime", "admittime",
            "first_careunit", "last_careunit"]
    leak_list = ", ".join(f"'{c}'" for c in leak)
    expected_cols = len(FEATURES) + 4  # + subject_id, hadm_id, stay_id, target

    return f"""{HEADER}
-- Validazione del dataset estratto. Da eseguire PRIMA di scaricarlo.
--
-- Tre blocchi, in tre query separate: struttura, copertura, intervalli.
-- Il primo e' quello che decide: se una riga riporta FALLITO il dataset non
-- va usato, e non va corretto a mano ma rigenerato dalla specifica.

-- ===========================================================================
-- 1. STRUTTURA E INTEGRITA'
-- ===========================================================================
WITH t AS (SELECT * FROM `{DATASET}.icu_features_v5`),
     c AS (SELECT COUNT(*) AS n, COUNT(DISTINCT stay_id) AS n_stay,
                  COUNT(DISTINCT subject_id) AS n_subj FROM t)
SELECT * FROM (
  SELECT 'righe' AS controllo, '74829' AS atteso, CAST(n AS STRING) AS osservato,
         IF(n = 74829, 'ok', 'FALLITO') AS esito FROM c
  UNION ALL
  SELECT 'stay_id distinti', '74829', CAST(n_stay AS STRING),
         IF(n_stay = 74829, 'ok', 'FALLITO') FROM c
  UNION ALL
  SELECT 'pazienti distinti', '54551', CAST(n_subj AS STRING),
         IF(n_subj = 54551, 'ok', 'FALLITO') FROM c
  UNION ALL
  SELECT 'una riga per stay', 'righe = stay_id', CONCAT(CAST(n AS STRING), ' / ', CAST(n_stay AS STRING)),
         IF(n = n_stay, 'ok', 'FALLITO') FROM c
  UNION ALL
  -- Le chiavi non possono mancare: una riga senza stay_id non e' collegabile
  -- alla coorte e non e' un record valido.
  SELECT 'chiavi complete', '0 nulle',
         CAST((SELECT COUNTIF(subject_id IS NULL OR hadm_id IS NULL
                           OR stay_id IS NULL OR target IS NULL) FROM t) AS STRING),
         IF((SELECT COUNTIF(subject_id IS NULL OR hadm_id IS NULL
                         OR stay_id IS NULL OR target IS NULL) FROM t) = 0,
            'ok', 'FALLITO')
  UNION ALL
  SELECT 'target binario', 'solo 0 e 1',
         CAST((SELECT COUNTIF(target NOT IN (0, 1)) FROM t) AS STRING),
         IF((SELECT COUNTIF(target NOT IN (0, 1)) FROM t) = 0, 'ok', 'FALLITO')
  UNION ALL
  -- Numero di colonne: una in piu' o in meno significa che la SQL non e' piu'
  -- allineata alla specifica, ed e' un errore silenzioso se non lo si controlla.
  SELECT 'numero di colonne', '{expected_cols}',
         CAST((SELECT COUNT(*) FROM `{DATASET}`.INFORMATION_SCHEMA.COLUMNS
                WHERE table_name = 'icu_features_v5') AS STRING),
         IF((SELECT COUNT(*) FROM `{DATASET}`.INFORMATION_SCHEMA.COLUMNS
              WHERE table_name = 'icu_features_v5') = {expected_cols},
            'ok', 'FALLITO')
  UNION ALL
  -- Nessuna colonna che definisca l'esito o la finestra puo' raggiungere il
  -- file: sarebbero leakage, e il controllo va fatto sui nomi perche' un
  -- refuso nella SELECT non si nota leggendo.
  SELECT 'nessuna colonna di leakage', '0',
         CAST((SELECT COUNT(*) FROM `{DATASET}`.INFORMATION_SCHEMA.COLUMNS
                WHERE table_name = 'icu_features_v5'
                  AND LOWER(column_name) IN ({leak_list})) AS STRING),
         IF((SELECT COUNT(*) FROM `{DATASET}`.INFORMATION_SCHEMA.COLUMNS
              WHERE table_name = 'icu_features_v5'
                AND LOWER(column_name) IN ({leak_list})) = 0, 'ok', 'FALLITO')
)
ORDER BY IF(esito = 'FALLITO', 0, 1), controllo;


-- ===========================================================================
-- 2. COPERTURA RICALCOLATA SUL DATASET FINALE
--
-- La colonna `attesa_pct` viene dal censimento per concetto. Uno scostamento
-- di piu' di un punto indica che il filtro di plausibilita' ha scartato piu'
-- valori del previsto, e va guardato prima di modellare.
--
-- morse_max e' il caso da controllare per primo: la sua attesa e' il minimo
-- fra le sei componenti prese singolarmente, quindi un limite superiore.
-- ===========================================================================
WITH t AS (SELECT * FROM `{DATASET}.icu_features_v5`)
SELECT feature, dominio, attesa_pct, n_presenti, copertura_pct,
       ROUND(copertura_pct - attesa_pct, 2) AS scostamento
FROM (
{(chr(10) + "  UNION ALL" + chr(10)).join(cov_rows)}
)
ORDER BY copertura_pct;


-- ===========================================================================
-- 3. INTERVALLI DI PLAUSIBILITA'
--
-- I filtri sono gia' applicati in staging: qui `fuori_intervallo` deve essere
-- zero ovunque. Un valore diverso da zero significa che l'assemblaggio ha
-- introdotto valori che lo staging aveva escluso, cioe' un errore di codice.
--
-- Per i punteggi compositi l'intervallo e' la somma degli intervalli delle
-- componenti: GCS 3-15, Braden 6-23, Morse 0-125.
-- ===========================================================================
WITH t AS (SELECT * FROM `{DATASET}.icu_features_v5`)
SELECT feature, minimo_ammesso, massimo_ammesso, fuori_intervallo,
       osservato_min, osservato_max,
       IF(fuori_intervallo = 0, 'ok', 'FALLITO') AS esito
FROM (
{(chr(10) + "  UNION ALL" + chr(10)).join(range_rows)}
)
ORDER BY IF(fuori_intervallo = 0, 1, 0), feature;
"""


def write_sql(outdir: Path) -> None:
    outdir.mkdir(parents=True, exist_ok=True)
    files = {
        "10_chart_staging_24h.sql":  sql_chart_staging(),
        "11_lab_staging_24h.sql":    sql_lab_staging(),
        "12_treatment_output_24h.sql": sql_treatment_output(),
        "13_assemble_features.sql":  sql_assemble(),
        "14_validate_features.sql":  sql_validate(),
    }
    for name, body in files.items():
        (outdir / name).write_text(body, encoding="utf-8")
        print(f"scritto {outdir / name}")
    runall = HEADER + (
        "-- ESECUZIONE COMPLETA, dai dati grezzi alla validazione.\n"
        "--\n"
        "-- Incollare tutto nella console BigQuery ed eseguire. I passi 10-12\n"
        "-- leggono MIMIC e creano le tabelle di staging; il 13 assembla il\n"
        "-- dataset leggendo solo lo staging; il 14 non crea nulla e stampa tre\n"
        "-- risultati da leggere: struttura, copertura, intervalli.\n"
        "--\n"
        "-- Nel pannello dei risultati la console mostra un esito per istruzione:\n"
        "-- le ultime tre sono quelle da guardare. Se una riga della prima\n"
        "-- riporta FALLITO il dataset non va scaricato.\n"
        "--\n"
        "-- Rieseguire dopo aver stretto una soglia di plausibilita' richiede i\n"
        "-- passi di staging piu' il 13; cambiare una direzione di aggregazione\n"
        "-- richiede il solo 13, che non tocca MIMIC.\n\n"
        + "\n\n".join(f"-- ===== {n} =====\n{b.split(chr(10), 2)[2]}"
                      for n, b in files.items())
    )
    (outdir / "run_all.sql").write_text(runall, encoding="utf-8")
    print(f"scritto {outdir / 'run_all.sql'}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--spec-output", default="reports/feature_spec.csv")
    p.add_argument("--sql-dir", default="sql")
    args = p.parse_args()

    validate()
    summary()
    write_spec(Path(args.spec_output))
    write_sql(Path(args.sql_dir))


if __name__ == "__main__":
    main()

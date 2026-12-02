-- Rifacimento con storetime (25/11/2026): censimento dei codici e copie degli esami (regola 4) con la regola nuova.
-- Ricalcola i numeri descrittivi dell'Appendice A e della sezione 6.3 che venivano dal censimento con il solo
-- charttime (sql/00_coverage_census.sql): 3.604 codici nella finestra, 2.025 numerici e 1.579 testuali, la copertura
-- dei farmaci (soluzione fisiologica 76,2%, noradrenalina 15,8%) e la copertura aggiunta dalle 18 copie degli esami.
-- Regola nuova: un valore conta se e' misurato nella finestra (charttime in [ingresso, ingresso + 24 h); per
-- inputevents e procedureevents l'intervallo si sovrappone alla finestra) E registrato entro l'ora 24
-- (storetime < ingresso + 24 h); storetime mancante = non disponibile all'ora 24.
-- Stesse definizioni del censimento: "numerico" = valuenum (chartevents, labevents), value (outputevents), amount
-- (inputevents), sempre (procedureevents); labevents collegato per hadm_id. Coorte da icustays come in sql/40-46.
-- Le colonne *_charttime ripetono il censimento vecchio e servono da controllo.
-- Uscita: SOLO CONTEGGI, nessuna riga di paziente (circa 3.650 righe, meno di 1 MB):
--   tabella = 'coorte'       n_charttime = numero di permanenze (74.829)
--   tabella = <tabella>      un codice: permanenze con almeno una riga (n_*) e con almeno un valore numerico (num_*)
--   tabella = 'solo_copia'   una delle 18 copie (itemid) con il suo referto originale (originale): permanenze che hanno
--                            la copia e non l'originale, cioe' la copertura che la copia aggiungerebbe
-- Scaricare in CSV (file locale) e salvare come Download/censimento_storetime.csv.
WITH co AS (
  SELECT stay_id, hadm_id,
         CAST(intime AS DATETIME) AS t0,
         DATETIME_ADD(CAST(intime AS DATETIME), INTERVAL 24 HOUR) AS t1
  FROM `physionet-data.mimiciv_3_1_icu.icustays`
  WHERE subject_id IS NOT NULL AND hadm_id IS NOT NULL AND stay_id IS NOT NULL
    AND intime IS NOT NULL AND outtime IS NOT NULL AND los IS NOT NULL
    AND los >= 1
),
ev AS (
  SELECT 'chartevents' AS tabella, ce.itemid, ce.stay_id,
         ce.valuenum IS NOT NULL AS num,
         IFNULL(CAST(ce.storetime AS DATETIME) < co.t1, FALSE) AS in_tempo
  FROM `physionet-data.mimiciv_3_1_icu.chartevents` AS ce
  JOIN co ON ce.stay_id = co.stay_id
  WHERE CAST(ce.charttime AS DATETIME) >= co.t0
    AND CAST(ce.charttime AS DATETIME) <  co.t1
  UNION ALL
  SELECT 'labevents', le.itemid, co.stay_id,
         le.valuenum IS NOT NULL,
         IFNULL(CAST(le.storetime AS DATETIME) < co.t1, FALSE)
  FROM `physionet-data.mimiciv_3_1_hosp.labevents` AS le
  JOIN co ON le.hadm_id = co.hadm_id
  WHERE CAST(le.charttime AS DATETIME) >= co.t0
    AND CAST(le.charttime AS DATETIME) <  co.t1
  UNION ALL
  SELECT 'outputevents', oe.itemid, oe.stay_id,
         oe.value IS NOT NULL,
         IFNULL(CAST(oe.storetime AS DATETIME) < co.t1, FALSE)
  FROM `physionet-data.mimiciv_3_1_icu.outputevents` AS oe
  JOIN co ON oe.stay_id = co.stay_id
  WHERE CAST(oe.charttime AS DATETIME) >= co.t0
    AND CAST(oe.charttime AS DATETIME) <  co.t1
  UNION ALL
  SELECT 'inputevents', ie.itemid, ie.stay_id,
         ie.amount IS NOT NULL,
         IFNULL(CAST(ie.storetime AS DATETIME) < co.t1, FALSE)
  FROM `physionet-data.mimiciv_3_1_icu.inputevents` AS ie
  JOIN co ON ie.stay_id = co.stay_id
  WHERE CAST(ie.starttime AS DATETIME) <  co.t1
    AND CAST(ie.endtime   AS DATETIME) >= co.t0
  UNION ALL
  SELECT 'procedureevents', pe.itemid, pe.stay_id,
         TRUE,
         IFNULL(CAST(pe.storetime AS DATETIME) < co.t1, FALSE)
  FROM `physionet-data.mimiciv_3_1_icu.procedureevents` AS pe
  JOIN co ON pe.stay_id = co.stay_id
  WHERE CAST(pe.starttime AS DATETIME) <  co.t1
    AND CAST(pe.endtime   AS DATETIME) >= co.t0
),
per_codice AS (
  SELECT tabella, itemid, CAST(NULL AS INT64) AS originale,
         COUNT(DISTINCT stay_id) AS n_charttime,
         COUNT(DISTINCT IF(num, stay_id, NULL)) AS num_charttime,
         COUNT(DISTINCT IF(in_tempo, stay_id, NULL)) AS n_storetime,
         COUNT(DISTINCT IF(num AND in_tempo, stay_id, NULL)) AS num_storetime
  FROM ev
  GROUP BY tabella, itemid
),
-- Regola 4: le 18 copie in chartevents e i referti originali in labevents (src/build_numeric_triage.py).
coppie AS (
  SELECT * FROM UNNEST([
    STRUCT(220645 AS copia, 50983 AS originale), (220602, 50902), (227442, 50971), (220615, 50912),
    (225624, 51006), (227443, 50882), (227073, 50868), (220621, 50931), (220545, 51221), (220228, 51222),
    (227457, 51265), (220546, 51301), (220635, 50960), (225677, 50970), (225625, 50893), (227467, 51237),
    (227465, 51274), (227466, 51275)])
),
presenze AS (
  SELECT stay_id, itemid,
         LOGICAL_OR(num) AS c,
         LOGICAL_OR(num AND in_tempo) AS s
  FROM ev
  WHERE (tabella = 'chartevents' AND itemid IN (SELECT copia FROM coppie))
     OR (tabella = 'labevents' AND itemid IN (SELECT originale FROM coppie))
  GROUP BY stay_id, itemid
),
solo_copia AS (
  SELECT 'solo_copia' AS tabella, p.copia AS itemid, p.originale,
         COUNTIF(k.c AND NOT IFNULL(o.c, FALSE)) AS n_charttime,
         COUNTIF(k.c AND NOT IFNULL(o.c, FALSE)) AS num_charttime,
         COUNTIF(k.s AND NOT IFNULL(o.s, FALSE)) AS n_storetime,
         COUNTIF(k.s AND NOT IFNULL(o.s, FALSE)) AS num_storetime
  FROM coppie AS p
  JOIN presenze AS k ON k.itemid = p.copia
  LEFT JOIN presenze AS o ON o.itemid = p.originale AND o.stay_id = k.stay_id
  GROUP BY p.copia, p.originale
)
SELECT 'coorte' AS tabella, CAST(NULL AS INT64) AS itemid, CAST(NULL AS INT64) AS originale,
       COUNT(*) AS n_charttime, CAST(NULL AS INT64) AS num_charttime,
       CAST(NULL AS INT64) AS n_storetime, CAST(NULL AS INT64) AS num_storetime
FROM co
UNION ALL
SELECT * FROM per_codice
UNION ALL
SELECT * FROM solo_copia
ORDER BY tabella, itemid;

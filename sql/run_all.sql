-- Generata da src/build_feature_spec.py. Non modificare a mano:
-- cambiare la specifica nello script e rigenerare.
-- ESECUZIONE COMPLETA, dai dati grezzi alla validazione.
--
-- Incollare tutto nella console BigQuery ed eseguire. I passi 10-12
-- leggono MIMIC e creano le tabelle di staging; il 13 assembla il
-- dataset leggendo solo lo staging; il 14 non crea nulla e stampa tre
-- risultati da leggere: struttura, copertura, intervalli.
--
-- Nel pannello dei risultati la console mostra un esito per istruzione:
-- le ultime tre sono quelle da guardare. Se una riga della prima
-- riporta FALLITO il dataset non va scaricato.
--
-- Rieseguire dopo aver stretto una soglia di plausibilita' richiede i
-- passi di staging piu' il 13; cambiare una direzione di aggregazione
-- richiede il solo 13, che non tocca MIMIC.

-- ===== 10_chart_staging_24h.sql =====

-- Una sola scansione di chartevents: tutti gli itemid insieme, ristretti alla
-- coorte e alla finestra. Conversione di unita' e filtro di plausibilita' qui,
-- cosi' l'aggregazione non vede mai un valore implausibile.
--
-- itemid resta in colonna perche' i punteggi compositi (GCS, Braden) devono
-- poter distinguere le componenti al momento della ricostruzione.

CREATE OR REPLACE TABLE `tesi-503322.thesis_mimic.chart_staging_24h` AS
SELECT stay_id, concept, itemid, charttime, value
FROM (
  SELECT
    ce.stay_id,
    CASE
      WHEN ce.itemid IN (226512, 226531) THEN 'weight'
      WHEN ce.itemid IN (220045) THEN 'hr'
      WHEN ce.itemid IN (220052, 220181, 225312) THEN 'map'
      WHEN ce.itemid IN (220050, 220179, 225309) THEN 'sbp'
      WHEN ce.itemid IN (220051, 220180, 225310) THEN 'dbp'
      WHEN ce.itemid IN (220277) THEN 'spo2'
      WHEN ce.itemid IN (220210, 224690) THEN 'rr'
      WHEN ce.itemid IN (223834) THEN 'o2_flow'
      WHEN ce.itemid IN (223835) THEN 'fio2'
      WHEN ce.itemid IN (228096) THEN 'rass'
      WHEN ce.itemid IN (223761, 223762) THEN 'temp'
      WHEN ce.itemid = 220739 THEN 'gcs'
      WHEN ce.itemid = 223900 THEN 'gcs'
      WHEN ce.itemid = 223901 THEN 'gcs'
      WHEN ce.itemid = 224054 THEN 'braden'
      WHEN ce.itemid = 224055 THEN 'braden'
      WHEN ce.itemid = 224056 THEN 'braden'
      WHEN ce.itemid = 224057 THEN 'braden'
      WHEN ce.itemid = 224058 THEN 'braden'
      WHEN ce.itemid = 224059 THEN 'braden'
      WHEN ce.itemid = 227341 THEN 'morse'
      WHEN ce.itemid = 227342 THEN 'morse'
      WHEN ce.itemid = 227343 THEN 'morse'
      WHEN ce.itemid = 227344 THEN 'morse'
      WHEN ce.itemid = 227345 THEN 'morse'
      WHEN ce.itemid = 227346 THEN 'morse'
    END AS concept,
    ce.itemid,
    CAST(ce.charttime AS DATETIME) AS charttime,
    CASE
      WHEN ce.itemid = 226531 THEN ce.valuenum * 0.45359237
      WHEN ce.itemid = 223835 THEN IF(ce.valuenum <= 1, ce.valuenum * 100, ce.valuenum)
      WHEN ce.itemid = 223761 THEN (ce.valuenum - 32) * 5.0 / 9.0
      WHEN ce.itemid = 223900 THEN IF(ce.value = 'No Response-ETT', 0, ce.valuenum)
      ELSE ce.valuenum
    END AS value
  FROM `physionet-data.mimiciv_3_1_icu.chartevents` AS ce
  INNER JOIN `tesi-503322.thesis_mimic.icu_cohort` AS co ON ce.stay_id = co.stay_id
  WHERE ce.itemid IN (220045, 220050, 220051, 220052, 220179, 220180, 220181, 220210, 220277, 220739, 223761, 223762, 223834, 223835, 223900, 223901, 224054, 224055, 224056, 224057, 224058, 224059, 224690, 225309, 225310, 225312, 226512, 226531, 227341, 227342, 227343, 227344, 227345, 227346, 228096)
    AND ce.valuenum IS NOT NULL
    AND CAST(ce.charttime AS DATETIME) >= CAST(co.intime AS DATETIME)
    AND CAST(ce.charttime AS DATETIME) <
        DATETIME_ADD(CAST(co.intime AS DATETIME), INTERVAL 24 HOUR)
)
WHERE concept IS NOT NULL
  AND (
      (concept = 'weight' AND value >= 30.0 AND value <= 300.0)
      OR
      (concept = 'hr' AND value > 0.0 AND value <= 300.0)
      OR
      (concept = 'map' AND value >= 20.0 AND value <= 300.0)
      OR
      (concept = 'sbp' AND value >= 30.0 AND value <= 300.0)
      OR
      (concept = 'dbp' AND value >= 10.0 AND value <= 200.0)
      OR
      (concept = 'spo2' AND value >= 50.0 AND value <= 100.0)
      OR
      (concept = 'rr' AND value > 0.0 AND value <= 70.0)
      OR
      (concept = 'o2_flow' AND value >= 0.0 AND value <= 100.0)
      OR
      (concept = 'fio2' AND value >= 21.0 AND value <= 100.0)
      OR
      (concept = 'rass' AND value >= -5.0 AND value <= 4.0)
      OR
      (concept = 'temp' AND value >= 10.0 AND value <= 50.0)
      OR
      (concept = 'gcs' AND itemid = 220739 AND value >= 1.0 AND value <= 4.0)
      OR
      (concept = 'gcs' AND itemid = 223900 AND value >= 0.0 AND value <= 5.0)
      OR
      (concept = 'gcs' AND itemid = 223901 AND value >= 1.0 AND value <= 6.0)
      OR
      (concept = 'braden' AND itemid = 224054 AND value >= 1.0 AND value <= 4.0)
      OR
      (concept = 'braden' AND itemid = 224055 AND value >= 1.0 AND value <= 4.0)
      OR
      (concept = 'braden' AND itemid = 224056 AND value >= 1.0 AND value <= 4.0)
      OR
      (concept = 'braden' AND itemid = 224057 AND value >= 1.0 AND value <= 4.0)
      OR
      (concept = 'braden' AND itemid = 224058 AND value >= 1.0 AND value <= 4.0)
      OR
      (concept = 'braden' AND itemid = 224059 AND value >= 1.0 AND value <= 3.0)
      OR
      (concept = 'morse' AND itemid = 227341 AND value >= 0.0 AND value <= 25.0)
      OR
      (concept = 'morse' AND itemid = 227342 AND value >= 0.0 AND value <= 15.0)
      OR
      (concept = 'morse' AND itemid = 227343 AND value >= 0.0 AND value <= 30.0)
      OR
      (concept = 'morse' AND itemid = 227344 AND value >= 0.0 AND value <= 20.0)
      OR
      (concept = 'morse' AND itemid = 227345 AND value >= 0.0 AND value <= 20.0)
      OR
      (concept = 'morse' AND itemid = 227346 AND value >= 0.0 AND value <= 15.0)
  );


-- ===== 11_lab_staging_24h.sql =====

-- labevents non possiede stay_id: il collegamento passa da hadm_id piu' la
-- stessa finestra, quindi un esame eseguito prima dell'ingresso in ICU o dopo
-- il prediction time viene escluso anche dentro lo stesso ricovero.
--
-- Sorgente unica: la trascrizione degli stessi esami in chartevents aggiunge
-- fra 0,15 e 0,65 punti di copertura (sql/01b_source_overlap.sql), quindi non
-- viene usata e non si mescolano due dosaggi con scale potenzialmente diverse.

CREATE OR REPLACE TABLE `tesi-503322.thesis_mimic.lab_staging_24h` AS
SELECT stay_id, concept, charttime, value
FROM (
  SELECT
    co.stay_id,
    CASE
      WHEN le.itemid = 50813 THEN 'lactate'
      WHEN le.itemid = 50912 THEN 'creatinine'
      WHEN le.itemid = 51006 THEN 'bun'
      WHEN le.itemid = 50885 THEN 'bilirubin'
      WHEN le.itemid = 51265 THEN 'platelets'
      WHEN le.itemid = 51237 THEN 'inr'
      WHEN le.itemid = 51274 THEN 'pt'
      WHEN le.itemid = 51275 THEN 'ptt'
      WHEN le.itemid = 51222 THEN 'hemoglobin'
      WHEN le.itemid = 51221 THEN 'hematocrit'
      WHEN le.itemid = 51279 THEN 'rbc'
      WHEN le.itemid = 51277 THEN 'rdw'
      WHEN le.itemid = 51301 THEN 'wbc'
      WHEN le.itemid = 50983 THEN 'sodium'
      WHEN le.itemid = 50971 THEN 'potassium'
      WHEN le.itemid = 50902 THEN 'chloride'
      WHEN le.itemid = 50882 THEN 'bicarbonate'
      WHEN le.itemid = 50931 THEN 'glucose'
      WHEN le.itemid = 50893 THEN 'calcium_total'
      WHEN le.itemid = 50960 THEN 'magnesium'
      WHEN le.itemid = 50970 THEN 'phosphate'
      WHEN le.itemid = 50820 THEN 'ph'
      WHEN le.itemid = 50818 THEN 'pco2'
      WHEN le.itemid = 50821 THEN 'pao2'
    END AS concept,
    CAST(le.charttime AS DATETIME) AS charttime,
    le.valuenum AS value
  FROM `physionet-data.mimiciv_3_1_hosp.labevents` AS le
  INNER JOIN `tesi-503322.thesis_mimic.icu_cohort` AS co ON le.hadm_id = co.hadm_id
  WHERE le.itemid IN (50813, 50818, 50820, 50821, 50882, 50885, 50893, 50902, 50912, 50931, 50960, 50970, 50971, 50983, 51006, 51221, 51222, 51237, 51265, 51274, 51275, 51277, 51279, 51301)
    AND le.valuenum IS NOT NULL
    AND CAST(le.charttime AS DATETIME) >= CAST(co.intime AS DATETIME)
    AND CAST(le.charttime AS DATETIME) <
        DATETIME_ADD(CAST(co.intime AS DATETIME), INTERVAL 24 HOUR)
)
WHERE concept IS NOT NULL
  AND (
      (concept = 'lactate' AND value >= 0.1 AND value <= 30.0)
      OR
      (concept = 'creatinine' AND value > 0.1 AND value <= 50.0)
      OR
      (concept = 'bun' AND value >= 0.0 AND value <= 300.0)
      OR
      (concept = 'bilirubin' AND value >= 0.0 AND value <= 80.0)
      OR
      (concept = 'platelets' AND value >= 0.0 AND value <= 2000.0)
      OR
      (concept = 'inr' AND value >= 0.5 AND value <= 20.0)
      OR
      (concept = 'pt' AND value >= 5.0 AND value <= 150.0)
      OR
      (concept = 'ptt' AND value >= 10.0 AND value <= 200.0)
      OR
      (concept = 'hemoglobin' AND value >= 2.0 AND value <= 25.0)
      OR
      (concept = 'hematocrit' AND value >= 5.0 AND value <= 75.0)
      OR
      (concept = 'rbc' AND value >= 0.5 AND value <= 10.0)
      OR
      (concept = 'rdw' AND value >= 5.0 AND value <= 40.0)
      OR
      (concept = 'wbc' AND value > 0.0 AND value <= 200.0)
      OR
      (concept = 'sodium' AND value >= 90.0 AND value <= 200.0)
      OR
      (concept = 'potassium' AND value >= 1.0 AND value <= 12.0)
      OR
      (concept = 'chloride' AND value >= 50.0 AND value <= 160.0)
      OR
      (concept = 'bicarbonate' AND value >= 5.0 AND value <= 60.0)
      OR
      (concept = 'glucose' AND value >= 10.0 AND value <= 2000.0)
      OR
      (concept = 'calcium_total' AND value >= 2.0 AND value <= 20.0)
      OR
      (concept = 'magnesium' AND value >= 0.2 AND value <= 15.0)
      OR
      (concept = 'phosphate' AND value >= 0.2 AND value <= 25.0)
      OR
      (concept = 'ph' AND value >= 6.5 AND value <= 8.0)
      OR
      (concept = 'pco2' AND value >= 5.0 AND value <= 200.0)
      OR
      (concept = 'pao2' AND value >= 20.0 AND value <= 700.0)
  );


-- ===== 12_treatment_output_24h.sql =====

-- Trattamenti e bilanci. Non sono misure del paziente ma decisioni del
-- clinico, registrate dentro la finestra e quindi note al prediction time.

CREATE OR REPLACE TABLE `tesi-503322.thesis_mimic.treatment_output_24h` AS

WITH cohort AS (
  SELECT stay_id,
         CAST(intime AS DATETIME) AS intime,
         DATETIME_ADD(CAST(intime AS DATETIME), INTERVAL 24 HOUR) AS pred_time
  FROM `tesi-503322.thesis_mimic.icu_cohort`
),

-- Vasopressori e inotropi: gli stessi farmaci su cui e' definita la componente
-- cardiovascolare del SOFA ai livelli 2, 3 e 4.
vaso AS (
  SELECT DISTINCT ie.stay_id
  FROM `physionet-data.mimiciv_3_1_icu.inputevents` AS ie
  INNER JOIN cohort AS co ON ie.stay_id = co.stay_id
  WHERE ie.itemid IN (221289, 221653, 221662, 221749, 221906, 222315)
    AND ie.amount > 0
    AND CAST(ie.starttime AS DATETIME) <  co.pred_time
    AND CAST(ie.endtime   AS DATETIME) >= co.intime
),

vent_inv AS (
  SELECT DISTINCT pe.stay_id
  FROM `physionet-data.mimiciv_3_1_icu.procedureevents` AS pe
  INNER JOIN cohort AS co ON pe.stay_id = co.stay_id
  WHERE pe.itemid = 225792
    AND CAST(pe.starttime AS DATETIME) <  co.pred_time
    AND CAST(pe.endtime   AS DATETIME) >= co.intime
),

vent_niv AS (
  SELECT DISTINCT pe.stay_id
  FROM `physionet-data.mimiciv_3_1_icu.procedureevents` AS pe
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
  FROM `physionet-data.mimiciv_3_1_icu.inputevents` AS ie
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
  FROM `physionet-data.mimiciv_3_1_icu.outputevents` AS oe
  INNER JOIN cohort AS co ON oe.stay_id = co.stay_id
  WHERE oe.itemid IN (226559, 226560, 226561, 226567, 226627, 226631, 227489)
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


-- ===== 13_assemble_features.sql =====

-- Assemblaggio: una riga per ICU stay, una colonna per feature.
--
-- I filtri di plausibilita' sono gia' stati applicati in staging e non vengono
-- ripetuti: stringere una soglia significa quindi rieseguire solo questo passo
-- e i due di staging restano validi.
--
-- I valori mancanti restano NULL: nessuna imputazione qui. Mediane, scaling e
-- quantita' data-driven del QUBO si stimano dopo lo split, sul solo training.

CREATE OR REPLACE TABLE `tesi-503322.thesis_mimic.icu_features_v5` AS

-- first_careunit non e' nella coorte congelata, che contiene solo chiavi,
-- timestamp e target: viene da icustays con un join sullo stay. Le colonne
-- che definiscono l'esito o la finestra (los, outtime) non vengono selezionate
-- e non possono quindi raggiungere il dataset.
WITH cohort AS (
  SELECT co.stay_id, co.subject_id, co.hadm_id, co.target,
         CAST(co.intime AS DATETIME) AS intime,
         icu.first_careunit
  FROM `tesi-503322.thesis_mimic.icu_cohort` AS co
  INNER JOIN `physionet-data.mimiciv_3_1_icu.icustays` AS icu ON icu.stay_id = co.stay_id
),

chart_agg AS (
  SELECT s.stay_id,
  MAX(IF(s.concept = 'weight', s.value, NULL)) AS weight_admit,
  MAX(IF(s.concept = 'hr', s.value, NULL)) AS hr_max,
  MIN(IF(s.concept = 'hr', s.value, NULL)) AS hr_min,
  MIN(IF(s.concept = 'map', s.value, NULL)) AS map_min,
  MAX(IF(s.concept = 'map', s.value, NULL)) AS map_max,
  MIN(IF(s.concept = 'sbp', s.value, NULL)) AS sbp_min,
  MIN(IF(s.concept = 'dbp', s.value, NULL)) AS dbp_min,
  MIN(IF(s.concept = 'spo2', s.value, NULL)) AS spo2_min,
  MAX(IF(s.concept = 'rr', s.value, NULL)) AS rr_max,
  MIN(IF(s.concept = 'rr', s.value, NULL)) AS rr_min,
  MAX(IF(s.concept = 'o2_flow', s.value, NULL)) AS o2_flow_max,
  MAX(IF(s.concept = 'fio2', s.value, NULL)) AS fio2_max,
  MIN(IF(s.concept = 'rass', s.value, NULL)) AS rass_min,
  MAX(IF(s.concept = 'temp', s.value, NULL)) AS temp_max,
  MIN(IF(s.concept = 'temp', s.value, NULL)) AS temp_min
  FROM `tesi-503322.thesis_mimic.chart_staging_24h` AS s
  GROUP BY s.stay_id
),

lab_agg AS (
  SELECT s.stay_id,
  MAX(IF(s.concept = 'lactate', s.value, NULL)) AS lactate_max,
  MAX(IF(s.concept = 'creatinine', s.value, NULL)) AS creatinine_max,
  MIN(IF(s.concept = 'creatinine', s.value, NULL)) AS creatinine_min,
  MAX(IF(s.concept = 'bun', s.value, NULL)) AS bun_max,
  MAX(IF(s.concept = 'bilirubin', s.value, NULL)) AS bilirubin_max,
  MIN(IF(s.concept = 'platelets', s.value, NULL)) AS platelets_min,
  MAX(IF(s.concept = 'inr', s.value, NULL)) AS inr_max,
  MAX(IF(s.concept = 'pt', s.value, NULL)) AS pt_max,
  MAX(IF(s.concept = 'ptt', s.value, NULL)) AS ptt_max,
  MIN(IF(s.concept = 'hemoglobin', s.value, NULL)) AS hemoglobin_min,
  MAX(IF(s.concept = 'hemoglobin', s.value, NULL)) AS hemoglobin_max,
  MIN(IF(s.concept = 'hematocrit', s.value, NULL)) AS hematocrit_min,
  MAX(IF(s.concept = 'hematocrit', s.value, NULL)) AS hematocrit_max,
  MIN(IF(s.concept = 'rbc', s.value, NULL)) AS rbc_min,
  MAX(IF(s.concept = 'rdw', s.value, NULL)) AS rdw_max,
  MAX(IF(s.concept = 'wbc', s.value, NULL)) AS wbc_max,
  MIN(IF(s.concept = 'wbc', s.value, NULL)) AS wbc_min,
  MIN(IF(s.concept = 'sodium', s.value, NULL)) AS sodium_min,
  MAX(IF(s.concept = 'sodium', s.value, NULL)) AS sodium_max,
  MAX(IF(s.concept = 'potassium', s.value, NULL)) AS potassium_max,
  MIN(IF(s.concept = 'potassium', s.value, NULL)) AS potassium_min,
  MAX(IF(s.concept = 'chloride', s.value, NULL)) AS chloride_max,
  MIN(IF(s.concept = 'bicarbonate', s.value, NULL)) AS bicarbonate_min,
  MAX(IF(s.concept = 'glucose', s.value, NULL)) AS glucose_max,
  MIN(IF(s.concept = 'calcium_total', s.value, NULL)) AS calcium_min,
  MAX(IF(s.concept = 'magnesium', s.value, NULL)) AS magnesium_max,
  MIN(IF(s.concept = 'phosphate', s.value, NULL)) AS phosphate_min,
  MAX(IF(s.concept = 'phosphate', s.value, NULL)) AS phosphate_max,
  MIN(IF(s.concept = 'ph', s.value, NULL)) AS ph_min,
  MAX(IF(s.concept = 'pco2', s.value, NULL)) AS pco2_max,
  MIN(IF(s.concept = 'pao2', s.value, NULL)) AS pao2_min
  FROM `tesi-503322.thesis_mimic.lab_staging_24h` AS s
  GROUP BY s.stay_id
),

-- gcs_min: il punteggio si ricostruisce sommando le componenti allo
-- STESSO charttime e solo se ci sono TUTTE (3 su 3); poi si prende il
-- minimo del totale sulla finestra. Sommare i valori peggiori di ciascuna
-- componente, presi in istanti diversi, produrrebbe un punteggio che nessun
-- momento della degenza ha mai avuto.
gcs_score AS (
  SELECT stay_id, MIN(total) AS gcs_min
  FROM (
    SELECT stay_id, charttime, IF(COUNTIF(itemid = 223900 AND value = 0) > 0, 15, SUM(value)) AS total
    FROM `tesi-503322.thesis_mimic.chart_staging_24h`
    WHERE concept = 'gcs'
    GROUP BY stay_id, charttime
    HAVING COUNT(DISTINCT itemid) = 3
  )
  GROUP BY stay_id
),
-- braden_min: il punteggio si ricostruisce sommando le componenti allo
-- STESSO charttime e solo se ci sono TUTTE (6 su 6); poi si prende il
-- minimo del totale sulla finestra. Sommare i valori peggiori di ciascuna
-- componente, presi in istanti diversi, produrrebbe un punteggio che nessun
-- momento della degenza ha mai avuto.
braden_score AS (
  SELECT stay_id, MIN(total) AS braden_min
  FROM (
    SELECT stay_id, charttime, SUM(value) AS total
    FROM `tesi-503322.thesis_mimic.chart_staging_24h`
    WHERE concept = 'braden'
    GROUP BY stay_id, charttime
    HAVING COUNT(DISTINCT itemid) = 6
  )
  GROUP BY stay_id
),
-- morse_max: il punteggio si ricostruisce sommando le componenti allo
-- STESSO charttime e solo se ci sono TUTTE (6 su 6); poi si prende il
-- massimo del totale sulla finestra. Sommare i valori peggiori di ciascuna
-- componente, presi in istanti diversi, produrrebbe un punteggio che nessun
-- momento della degenza ha mai avuto.
morse_score AS (
  SELECT stay_id, MAX(total) AS morse_max
  FROM (
    SELECT stay_id, charttime, SUM(value) AS total
    FROM `tesi-503322.thesis_mimic.chart_staging_24h`
    WHERE concept = 'morse'
    GROUP BY stay_id, charttime
    HAVING COUNT(DISTINCT itemid) = 6
  )
  GROUP BY stay_id
),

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
       FROM `physionet-data.mimiciv_3_1_icu.icustays` AS pr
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
  INNER JOIN `physionet-data.mimiciv_3_1_hosp.patients`   AS pa ON pa.subject_id = co.subject_id
  INNER JOIN `physionet-data.mimiciv_3_1_hosp.admissions` AS ad ON ad.hadm_id   = co.hadm_id
)

SELECT
  co.subject_id, co.hadm_id, co.stay_id, co.target,
  st.admission_urgent, st.age, st.careunit_cardiac, st.careunit_surgical,
  st.gender_m, st.n_prior_icu_stays, st.pre_icu_hours,
  ch.* EXCEPT (stay_id),
  la.* EXCEPT (stay_id),
  gcs_s.gcs_min,
  braden_s.braden_min,
  morse_s.morse_max,
  tr.vasopressor_any, tr.vent_invasive_any, tr.vent_noninvasive_any,
  tr.fluid_input_24h, tr.urine_output_24h
FROM cohort AS co
LEFT JOIN static    AS st USING (stay_id)
LEFT JOIN chart_agg AS ch USING (stay_id)
LEFT JOIN lab_agg   AS la USING (stay_id)
LEFT JOIN gcs_score AS gcs_s USING (stay_id)
LEFT JOIN braden_score AS braden_s USING (stay_id)
LEFT JOIN morse_score AS morse_s USING (stay_id)
LEFT JOIN `tesi-503322.thesis_mimic.treatment_output_24h` AS tr USING (stay_id);


-- ===== 14_validate_features.sql =====

-- Validazione del dataset estratto. Da eseguire PRIMA di scaricarlo.
--
-- Tre blocchi, in tre query separate: struttura, copertura, intervalli.
-- Il primo e' quello che decide: se una riga riporta FALLITO il dataset non
-- va usato, e non va corretto a mano ma rigenerato dalla specifica.

-- ===========================================================================
-- 1. STRUTTURA E INTEGRITA'
-- ===========================================================================
WITH t AS (SELECT * FROM `tesi-503322.thesis_mimic.icu_features_v5`),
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
  SELECT 'numero di colonne', '65',
         CAST((SELECT COUNT(*) FROM `tesi-503322.thesis_mimic`.INFORMATION_SCHEMA.COLUMNS
                WHERE table_name = 'icu_features_v5') AS STRING),
         IF((SELECT COUNT(*) FROM `tesi-503322.thesis_mimic`.INFORMATION_SCHEMA.COLUMNS
              WHERE table_name = 'icu_features_v5') = 65,
            'ok', 'FALLITO')
  UNION ALL
  -- Nessuna colonna che definisca l'esito o la finestra puo' raggiungere il
  -- file: sarebbero leakage, e il controllo va fatto sui nomi perche' un
  -- refuso nella SELECT non si nota leggendo.
  SELECT 'nessuna colonna di leakage', '0',
         CAST((SELECT COUNT(*) FROM `tesi-503322.thesis_mimic`.INFORMATION_SCHEMA.COLUMNS
                WHERE table_name = 'icu_features_v5'
                  AND LOWER(column_name) IN ('los', 'outtime', 'intime', 'dischtime', 'deathtime', 'admittime', 'first_careunit', 'last_careunit')) AS STRING),
         IF((SELECT COUNT(*) FROM `tesi-503322.thesis_mimic`.INFORMATION_SCHEMA.COLUMNS
              WHERE table_name = 'icu_features_v5'
                AND LOWER(column_name) IN ('los', 'outtime', 'intime', 'dischtime', 'deathtime', 'admittime', 'first_careunit', 'last_careunit')) = 0, 'ok', 'FALLITO')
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
WITH t AS (SELECT * FROM `tesi-503322.thesis_mimic.icu_features_v5`)
SELECT feature, dominio, attesa_pct, n_presenti, copertura_pct,
       ROUND(copertura_pct - attesa_pct, 2) AS scostamento
FROM (
  SELECT 'admission_urgent' AS feature, 'Context' AS dominio, 100.0 AS attesa_pct, COUNTIF(admission_urgent IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(admission_urgent IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'age' AS feature, 'Context' AS dominio, 100.0 AS attesa_pct, COUNTIF(age IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(age IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'careunit_cardiac' AS feature, 'Context' AS dominio, 100.0 AS attesa_pct, COUNTIF(careunit_cardiac IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(careunit_cardiac IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'careunit_surgical' AS feature, 'Context' AS dominio, 100.0 AS attesa_pct, COUNTIF(careunit_surgical IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(careunit_surgical IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'gender_m' AS feature, 'Context' AS dominio, 100.0 AS attesa_pct, COUNTIF(gender_m IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(gender_m IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'n_prior_icu_stays' AS feature, 'Context' AS dominio, 100.0 AS attesa_pct, COUNTIF(n_prior_icu_stays IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(n_prior_icu_stays IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'pre_icu_hours' AS feature, 'Context' AS dominio, 99.61 AS attesa_pct, COUNTIF(pre_icu_hours IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(pre_icu_hours IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'weight_admit' AS feature, 'Anthropometry' AS dominio, 67.32 AS attesa_pct, COUNTIF(weight_admit IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(weight_admit IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'hr_max' AS feature, 'Cardiovascular' AS dominio, 99.9 AS attesa_pct, COUNTIF(hr_max IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(hr_max IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'hr_min' AS feature, 'Cardiovascular' AS dominio, 99.9 AS attesa_pct, COUNTIF(hr_min IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(hr_min IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'map_min' AS feature, 'Cardiovascular' AS dominio, 99.87 AS attesa_pct, COUNTIF(map_min IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(map_min IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'map_max' AS feature, 'Cardiovascular' AS dominio, 99.87 AS attesa_pct, COUNTIF(map_max IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(map_max IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'sbp_min' AS feature, 'Cardiovascular' AS dominio, 99.85 AS attesa_pct, COUNTIF(sbp_min IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(sbp_min IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'dbp_min' AS feature, 'Cardiovascular' AS dominio, 99.85 AS attesa_pct, COUNTIF(dbp_min IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(dbp_min IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'lactate_max' AS feature, 'Cardiovascular' AS dominio, 59.05 AS attesa_pct, COUNTIF(lactate_max IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(lactate_max IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'spo2_min' AS feature, 'Respiratory' AS dominio, 99.87 AS attesa_pct, COUNTIF(spo2_min IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(spo2_min IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'rr_max' AS feature, 'Respiratory' AS dominio, 99.75 AS attesa_pct, COUNTIF(rr_max IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(rr_max IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'rr_min' AS feature, 'Respiratory' AS dominio, 99.75 AS attesa_pct, COUNTIF(rr_min IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(rr_min IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'o2_flow_max' AS feature, 'Respiratory' AS dominio, 60.83 AS attesa_pct, COUNTIF(o2_flow_max IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(o2_flow_max IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'fio2_max' AS feature, 'Respiratory' AS dominio, 52.59 AS attesa_pct, COUNTIF(fio2_max IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(fio2_max IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'gcs_min' AS feature, 'Neurological' AS dominio, 99.82 AS attesa_pct, COUNTIF(gcs_min IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(gcs_min IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'rass_min' AS feature, 'Neurological' AS dominio, 89.23 AS attesa_pct, COUNTIF(rass_min IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(rass_min IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'braden_min' AS feature, 'Functional' AS dominio, 99.55 AS attesa_pct, COUNTIF(braden_min IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(braden_min IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'morse_max' AS feature, 'Functional' AS dominio, 96.67 AS attesa_pct, COUNTIF(morse_max IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(morse_max IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'creatinine_max' AS feature, 'Renal' AS dominio, 98.4 AS attesa_pct, COUNTIF(creatinine_max IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(creatinine_max IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'creatinine_min' AS feature, 'Renal' AS dominio, 98.4 AS attesa_pct, COUNTIF(creatinine_min IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(creatinine_min IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'bun_max' AS feature, 'Renal' AS dominio, 98.38 AS attesa_pct, COUNTIF(bun_max IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(bun_max IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'urine_output_24h' AS feature, 'Renal' AS dominio, 71.41 AS attesa_pct, COUNTIF(urine_output_24h IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(urine_output_24h IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'bilirubin_max' AS feature, 'Hepatic' AS dominio, 45.2 AS attesa_pct, COUNTIF(bilirubin_max IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(bilirubin_max IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'platelets_min' AS feature, 'Coagulation' AS dominio, 97.92 AS attesa_pct, COUNTIF(platelets_min IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(platelets_min IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'inr_max' AS feature, 'Coagulation' AS dominio, 84.23 AS attesa_pct, COUNTIF(inr_max IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(inr_max IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'pt_max' AS feature, 'Coagulation' AS dominio, 84.23 AS attesa_pct, COUNTIF(pt_max IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(pt_max IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'ptt_max' AS feature, 'Coagulation' AS dominio, 83.54 AS attesa_pct, COUNTIF(ptt_max IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(ptt_max IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'hemoglobin_min' AS feature, 'Haematology' AS dominio, 97.91 AS attesa_pct, COUNTIF(hemoglobin_min IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(hemoglobin_min IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'hemoglobin_max' AS feature, 'Haematology' AS dominio, 97.91 AS attesa_pct, COUNTIF(hemoglobin_max IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(hemoglobin_max IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'hematocrit_min' AS feature, 'Haematology' AS dominio, 98.06 AS attesa_pct, COUNTIF(hematocrit_min IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(hematocrit_min IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'hematocrit_max' AS feature, 'Haematology' AS dominio, 98.06 AS attesa_pct, COUNTIF(hematocrit_max IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(hematocrit_max IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'rbc_min' AS feature, 'Haematology' AS dominio, 97.9 AS attesa_pct, COUNTIF(rbc_min IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(rbc_min IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'rdw_max' AS feature, 'Haematology' AS dominio, 97.84 AS attesa_pct, COUNTIF(rdw_max IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(rdw_max IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'wbc_max' AS feature, 'Haematology' AS dominio, 97.92 AS attesa_pct, COUNTIF(wbc_max IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(wbc_max IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'wbc_min' AS feature, 'Haematology' AS dominio, 97.92 AS attesa_pct, COUNTIF(wbc_min IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(wbc_min IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'sodium_min' AS feature, 'Metabolic' AS dominio, 98.42 AS attesa_pct, COUNTIF(sodium_min IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(sodium_min IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'sodium_max' AS feature, 'Metabolic' AS dominio, 98.42 AS attesa_pct, COUNTIF(sodium_max IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(sodium_max IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'potassium_max' AS feature, 'Metabolic' AS dominio, 98.37 AS attesa_pct, COUNTIF(potassium_max IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(potassium_max IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'potassium_min' AS feature, 'Metabolic' AS dominio, 98.37 AS attesa_pct, COUNTIF(potassium_min IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(potassium_min IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'chloride_max' AS feature, 'Metabolic' AS dominio, 98.42 AS attesa_pct, COUNTIF(chloride_max IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(chloride_max IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'bicarbonate_min' AS feature, 'Metabolic' AS dominio, 98.38 AS attesa_pct, COUNTIF(bicarbonate_min IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(bicarbonate_min IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'glucose_max' AS feature, 'Metabolic' AS dominio, 98.01 AS attesa_pct, COUNTIF(glucose_max IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(glucose_max IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'calcium_min' AS feature, 'Metabolic' AS dominio, 90.85 AS attesa_pct, COUNTIF(calcium_min IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(calcium_min IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'magnesium_max' AS feature, 'Metabolic' AS dominio, 95.29 AS attesa_pct, COUNTIF(magnesium_max IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(magnesium_max IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'phosphate_min' AS feature, 'Metabolic' AS dominio, 91.66 AS attesa_pct, COUNTIF(phosphate_min IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(phosphate_min IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'phosphate_max' AS feature, 'Metabolic' AS dominio, 91.66 AS attesa_pct, COUNTIF(phosphate_max IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(phosphate_max IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'ph_min' AS feature, 'Blood gas' AS dominio, 62.1 AS attesa_pct, COUNTIF(ph_min IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(ph_min IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'pco2_max' AS feature, 'Blood gas' AS dominio, 60.11 AS attesa_pct, COUNTIF(pco2_max IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(pco2_max IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'pao2_min' AS feature, 'Blood gas' AS dominio, 60.12 AS attesa_pct, COUNTIF(pao2_min IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(pao2_min IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'temp_max' AS feature, 'Thermoregulation' AS dominio, 97.21 AS attesa_pct, COUNTIF(temp_max IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(temp_max IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'temp_min' AS feature, 'Thermoregulation' AS dominio, 97.21 AS attesa_pct, COUNTIF(temp_min IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(temp_min IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'vasopressor_any' AS feature, 'Treatment' AS dominio, NULL AS attesa_pct, COUNTIF(vasopressor_any IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(vasopressor_any IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'vent_invasive_any' AS feature, 'Treatment' AS dominio, NULL AS attesa_pct, COUNTIF(vent_invasive_any IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(vent_invasive_any IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'vent_noninvasive_any' AS feature, 'Treatment' AS dominio, NULL AS attesa_pct, COUNTIF(vent_noninvasive_any IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(vent_noninvasive_any IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
  UNION ALL
  SELECT 'fluid_input_24h' AS feature, 'Treatment' AS dominio, NULL AS attesa_pct, COUNTIF(fluid_input_24h IS NOT NULL) AS n_presenti, ROUND(100.0 * COUNTIF(fluid_input_24h IS NOT NULL) / COUNT(*), 2) AS copertura_pct FROM t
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
WITH t AS (SELECT * FROM `tesi-503322.thesis_mimic.icu_features_v5`)
SELECT feature, minimo_ammesso, massimo_ammesso, fuori_intervallo,
       osservato_min, osservato_max,
       IF(fuori_intervallo = 0, 'ok', 'FALLITO') AS esito
FROM (
  SELECT 'weight_admit' AS feature, 30.0 AS minimo_ammesso, 300.0 AS massimo_ammesso, COUNTIF(weight_admit < 30.0 OR weight_admit > 300.0) AS fuori_intervallo, ROUND(MIN(weight_admit), 3) AS osservato_min, ROUND(MAX(weight_admit), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'hr_max' AS feature, 0.0 AS minimo_ammesso, 300.0 AS massimo_ammesso, COUNTIF(hr_max < 0.0 OR hr_max > 300.0) AS fuori_intervallo, ROUND(MIN(hr_max), 3) AS osservato_min, ROUND(MAX(hr_max), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'hr_min' AS feature, 0.0 AS minimo_ammesso, 300.0 AS massimo_ammesso, COUNTIF(hr_min < 0.0 OR hr_min > 300.0) AS fuori_intervallo, ROUND(MIN(hr_min), 3) AS osservato_min, ROUND(MAX(hr_min), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'map_min' AS feature, 20.0 AS minimo_ammesso, 300.0 AS massimo_ammesso, COUNTIF(map_min < 20.0 OR map_min > 300.0) AS fuori_intervallo, ROUND(MIN(map_min), 3) AS osservato_min, ROUND(MAX(map_min), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'map_max' AS feature, 20.0 AS minimo_ammesso, 300.0 AS massimo_ammesso, COUNTIF(map_max < 20.0 OR map_max > 300.0) AS fuori_intervallo, ROUND(MIN(map_max), 3) AS osservato_min, ROUND(MAX(map_max), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'sbp_min' AS feature, 30.0 AS minimo_ammesso, 300.0 AS massimo_ammesso, COUNTIF(sbp_min < 30.0 OR sbp_min > 300.0) AS fuori_intervallo, ROUND(MIN(sbp_min), 3) AS osservato_min, ROUND(MAX(sbp_min), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'dbp_min' AS feature, 10.0 AS minimo_ammesso, 200.0 AS massimo_ammesso, COUNTIF(dbp_min < 10.0 OR dbp_min > 200.0) AS fuori_intervallo, ROUND(MIN(dbp_min), 3) AS osservato_min, ROUND(MAX(dbp_min), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'lactate_max' AS feature, 0.1 AS minimo_ammesso, 30.0 AS massimo_ammesso, COUNTIF(lactate_max < 0.1 OR lactate_max > 30.0) AS fuori_intervallo, ROUND(MIN(lactate_max), 3) AS osservato_min, ROUND(MAX(lactate_max), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'spo2_min' AS feature, 50.0 AS minimo_ammesso, 100.0 AS massimo_ammesso, COUNTIF(spo2_min < 50.0 OR spo2_min > 100.0) AS fuori_intervallo, ROUND(MIN(spo2_min), 3) AS osservato_min, ROUND(MAX(spo2_min), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'rr_max' AS feature, 0.0 AS minimo_ammesso, 70.0 AS massimo_ammesso, COUNTIF(rr_max < 0.0 OR rr_max > 70.0) AS fuori_intervallo, ROUND(MIN(rr_max), 3) AS osservato_min, ROUND(MAX(rr_max), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'rr_min' AS feature, 0.0 AS minimo_ammesso, 70.0 AS massimo_ammesso, COUNTIF(rr_min < 0.0 OR rr_min > 70.0) AS fuori_intervallo, ROUND(MIN(rr_min), 3) AS osservato_min, ROUND(MAX(rr_min), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'o2_flow_max' AS feature, 0.0 AS minimo_ammesso, 100.0 AS massimo_ammesso, COUNTIF(o2_flow_max < 0.0 OR o2_flow_max > 100.0) AS fuori_intervallo, ROUND(MIN(o2_flow_max), 3) AS osservato_min, ROUND(MAX(o2_flow_max), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'fio2_max' AS feature, 21.0 AS minimo_ammesso, 100.0 AS massimo_ammesso, COUNTIF(fio2_max < 21.0 OR fio2_max > 100.0) AS fuori_intervallo, ROUND(MIN(fio2_max), 3) AS osservato_min, ROUND(MAX(fio2_max), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'rass_min' AS feature, -5.0 AS minimo_ammesso, 4.0 AS massimo_ammesso, COUNTIF(rass_min < -5.0 OR rass_min > 4.0) AS fuori_intervallo, ROUND(MIN(rass_min), 3) AS osservato_min, ROUND(MAX(rass_min), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'creatinine_max' AS feature, 0.1 AS minimo_ammesso, 50.0 AS massimo_ammesso, COUNTIF(creatinine_max < 0.1 OR creatinine_max > 50.0) AS fuori_intervallo, ROUND(MIN(creatinine_max), 3) AS osservato_min, ROUND(MAX(creatinine_max), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'creatinine_min' AS feature, 0.1 AS minimo_ammesso, 50.0 AS massimo_ammesso, COUNTIF(creatinine_min < 0.1 OR creatinine_min > 50.0) AS fuori_intervallo, ROUND(MIN(creatinine_min), 3) AS osservato_min, ROUND(MAX(creatinine_min), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'bun_max' AS feature, 0.0 AS minimo_ammesso, 300.0 AS massimo_ammesso, COUNTIF(bun_max < 0.0 OR bun_max > 300.0) AS fuori_intervallo, ROUND(MIN(bun_max), 3) AS osservato_min, ROUND(MAX(bun_max), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'urine_output_24h' AS feature, 0.0 AS minimo_ammesso, 20000.0 AS massimo_ammesso, COUNTIF(urine_output_24h < 0.0 OR urine_output_24h > 20000.0) AS fuori_intervallo, ROUND(MIN(urine_output_24h), 3) AS osservato_min, ROUND(MAX(urine_output_24h), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'bilirubin_max' AS feature, 0.0 AS minimo_ammesso, 80.0 AS massimo_ammesso, COUNTIF(bilirubin_max < 0.0 OR bilirubin_max > 80.0) AS fuori_intervallo, ROUND(MIN(bilirubin_max), 3) AS osservato_min, ROUND(MAX(bilirubin_max), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'platelets_min' AS feature, 0.0 AS minimo_ammesso, 2000.0 AS massimo_ammesso, COUNTIF(platelets_min < 0.0 OR platelets_min > 2000.0) AS fuori_intervallo, ROUND(MIN(platelets_min), 3) AS osservato_min, ROUND(MAX(platelets_min), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'inr_max' AS feature, 0.5 AS minimo_ammesso, 20.0 AS massimo_ammesso, COUNTIF(inr_max < 0.5 OR inr_max > 20.0) AS fuori_intervallo, ROUND(MIN(inr_max), 3) AS osservato_min, ROUND(MAX(inr_max), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'pt_max' AS feature, 5.0 AS minimo_ammesso, 150.0 AS massimo_ammesso, COUNTIF(pt_max < 5.0 OR pt_max > 150.0) AS fuori_intervallo, ROUND(MIN(pt_max), 3) AS osservato_min, ROUND(MAX(pt_max), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'ptt_max' AS feature, 10.0 AS minimo_ammesso, 200.0 AS massimo_ammesso, COUNTIF(ptt_max < 10.0 OR ptt_max > 200.0) AS fuori_intervallo, ROUND(MIN(ptt_max), 3) AS osservato_min, ROUND(MAX(ptt_max), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'hemoglobin_min' AS feature, 2.0 AS minimo_ammesso, 25.0 AS massimo_ammesso, COUNTIF(hemoglobin_min < 2.0 OR hemoglobin_min > 25.0) AS fuori_intervallo, ROUND(MIN(hemoglobin_min), 3) AS osservato_min, ROUND(MAX(hemoglobin_min), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'hemoglobin_max' AS feature, 2.0 AS minimo_ammesso, 25.0 AS massimo_ammesso, COUNTIF(hemoglobin_max < 2.0 OR hemoglobin_max > 25.0) AS fuori_intervallo, ROUND(MIN(hemoglobin_max), 3) AS osservato_min, ROUND(MAX(hemoglobin_max), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'hematocrit_min' AS feature, 5.0 AS minimo_ammesso, 75.0 AS massimo_ammesso, COUNTIF(hematocrit_min < 5.0 OR hematocrit_min > 75.0) AS fuori_intervallo, ROUND(MIN(hematocrit_min), 3) AS osservato_min, ROUND(MAX(hematocrit_min), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'hematocrit_max' AS feature, 5.0 AS minimo_ammesso, 75.0 AS massimo_ammesso, COUNTIF(hematocrit_max < 5.0 OR hematocrit_max > 75.0) AS fuori_intervallo, ROUND(MIN(hematocrit_max), 3) AS osservato_min, ROUND(MAX(hematocrit_max), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'rbc_min' AS feature, 0.5 AS minimo_ammesso, 10.0 AS massimo_ammesso, COUNTIF(rbc_min < 0.5 OR rbc_min > 10.0) AS fuori_intervallo, ROUND(MIN(rbc_min), 3) AS osservato_min, ROUND(MAX(rbc_min), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'rdw_max' AS feature, 5.0 AS minimo_ammesso, 40.0 AS massimo_ammesso, COUNTIF(rdw_max < 5.0 OR rdw_max > 40.0) AS fuori_intervallo, ROUND(MIN(rdw_max), 3) AS osservato_min, ROUND(MAX(rdw_max), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'wbc_max' AS feature, 0.0 AS minimo_ammesso, 200.0 AS massimo_ammesso, COUNTIF(wbc_max < 0.0 OR wbc_max > 200.0) AS fuori_intervallo, ROUND(MIN(wbc_max), 3) AS osservato_min, ROUND(MAX(wbc_max), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'wbc_min' AS feature, 0.0 AS minimo_ammesso, 200.0 AS massimo_ammesso, COUNTIF(wbc_min < 0.0 OR wbc_min > 200.0) AS fuori_intervallo, ROUND(MIN(wbc_min), 3) AS osservato_min, ROUND(MAX(wbc_min), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'sodium_min' AS feature, 90.0 AS minimo_ammesso, 200.0 AS massimo_ammesso, COUNTIF(sodium_min < 90.0 OR sodium_min > 200.0) AS fuori_intervallo, ROUND(MIN(sodium_min), 3) AS osservato_min, ROUND(MAX(sodium_min), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'sodium_max' AS feature, 90.0 AS minimo_ammesso, 200.0 AS massimo_ammesso, COUNTIF(sodium_max < 90.0 OR sodium_max > 200.0) AS fuori_intervallo, ROUND(MIN(sodium_max), 3) AS osservato_min, ROUND(MAX(sodium_max), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'potassium_max' AS feature, 1.0 AS minimo_ammesso, 12.0 AS massimo_ammesso, COUNTIF(potassium_max < 1.0 OR potassium_max > 12.0) AS fuori_intervallo, ROUND(MIN(potassium_max), 3) AS osservato_min, ROUND(MAX(potassium_max), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'potassium_min' AS feature, 1.0 AS minimo_ammesso, 12.0 AS massimo_ammesso, COUNTIF(potassium_min < 1.0 OR potassium_min > 12.0) AS fuori_intervallo, ROUND(MIN(potassium_min), 3) AS osservato_min, ROUND(MAX(potassium_min), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'chloride_max' AS feature, 50.0 AS minimo_ammesso, 160.0 AS massimo_ammesso, COUNTIF(chloride_max < 50.0 OR chloride_max > 160.0) AS fuori_intervallo, ROUND(MIN(chloride_max), 3) AS osservato_min, ROUND(MAX(chloride_max), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'bicarbonate_min' AS feature, 5.0 AS minimo_ammesso, 60.0 AS massimo_ammesso, COUNTIF(bicarbonate_min < 5.0 OR bicarbonate_min > 60.0) AS fuori_intervallo, ROUND(MIN(bicarbonate_min), 3) AS osservato_min, ROUND(MAX(bicarbonate_min), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'glucose_max' AS feature, 10.0 AS minimo_ammesso, 2000.0 AS massimo_ammesso, COUNTIF(glucose_max < 10.0 OR glucose_max > 2000.0) AS fuori_intervallo, ROUND(MIN(glucose_max), 3) AS osservato_min, ROUND(MAX(glucose_max), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'calcium_min' AS feature, 2.0 AS minimo_ammesso, 20.0 AS massimo_ammesso, COUNTIF(calcium_min < 2.0 OR calcium_min > 20.0) AS fuori_intervallo, ROUND(MIN(calcium_min), 3) AS osservato_min, ROUND(MAX(calcium_min), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'magnesium_max' AS feature, 0.2 AS minimo_ammesso, 15.0 AS massimo_ammesso, COUNTIF(magnesium_max < 0.2 OR magnesium_max > 15.0) AS fuori_intervallo, ROUND(MIN(magnesium_max), 3) AS osservato_min, ROUND(MAX(magnesium_max), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'phosphate_min' AS feature, 0.2 AS minimo_ammesso, 25.0 AS massimo_ammesso, COUNTIF(phosphate_min < 0.2 OR phosphate_min > 25.0) AS fuori_intervallo, ROUND(MIN(phosphate_min), 3) AS osservato_min, ROUND(MAX(phosphate_min), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'phosphate_max' AS feature, 0.2 AS minimo_ammesso, 25.0 AS massimo_ammesso, COUNTIF(phosphate_max < 0.2 OR phosphate_max > 25.0) AS fuori_intervallo, ROUND(MIN(phosphate_max), 3) AS osservato_min, ROUND(MAX(phosphate_max), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'ph_min' AS feature, 6.5 AS minimo_ammesso, 8.0 AS massimo_ammesso, COUNTIF(ph_min < 6.5 OR ph_min > 8.0) AS fuori_intervallo, ROUND(MIN(ph_min), 3) AS osservato_min, ROUND(MAX(ph_min), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'pco2_max' AS feature, 5.0 AS minimo_ammesso, 200.0 AS massimo_ammesso, COUNTIF(pco2_max < 5.0 OR pco2_max > 200.0) AS fuori_intervallo, ROUND(MIN(pco2_max), 3) AS osservato_min, ROUND(MAX(pco2_max), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'pao2_min' AS feature, 20.0 AS minimo_ammesso, 700.0 AS massimo_ammesso, COUNTIF(pao2_min < 20.0 OR pao2_min > 700.0) AS fuori_intervallo, ROUND(MIN(pao2_min), 3) AS osservato_min, ROUND(MAX(pao2_min), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'temp_max' AS feature, 10.0 AS minimo_ammesso, 50.0 AS massimo_ammesso, COUNTIF(temp_max < 10.0 OR temp_max > 50.0) AS fuori_intervallo, ROUND(MIN(temp_max), 3) AS osservato_min, ROUND(MAX(temp_max), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'temp_min' AS feature, 10.0 AS minimo_ammesso, 50.0 AS massimo_ammesso, COUNTIF(temp_min < 10.0 OR temp_min > 50.0) AS fuori_intervallo, ROUND(MIN(temp_min), 3) AS osservato_min, ROUND(MAX(temp_min), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'fluid_input_24h' AS feature, 0.0 AS minimo_ammesso, 50000.0 AS massimo_ammesso, COUNTIF(fluid_input_24h < 0.0 OR fluid_input_24h > 50000.0) AS fuori_intervallo, ROUND(MIN(fluid_input_24h), 3) AS osservato_min, ROUND(MAX(fluid_input_24h), 3) AS osservato_max FROM t
  UNION ALL
  SELECT 'gcs_min', 2.0, 15.0, COUNTIF(gcs_min < 2.0 OR gcs_min > 15.0), ROUND(MIN(gcs_min), 3), ROUND(MAX(gcs_min), 3) FROM t
  UNION ALL
  SELECT 'braden_min', 6.0, 23.0, COUNTIF(braden_min < 6.0 OR braden_min > 23.0), ROUND(MIN(braden_min), 3), ROUND(MAX(braden_min), 3) FROM t
  UNION ALL
  SELECT 'morse_max', 0.0, 125.0, COUNTIF(morse_max < 0.0 OR morse_max > 125.0), ROUND(MIN(morse_max), 3), ROUND(MAX(morse_max), 3) FROM t
)
ORDER BY IF(fuori_intervallo = 0, 1, 0), feature;

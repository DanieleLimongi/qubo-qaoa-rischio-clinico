-- Generata da src/build_feature_spec.py. Non modificare a mano:
-- cambiare la specifica nello script e rigenerare.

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

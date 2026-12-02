-- Generata da src/build_feature_spec.py. Non modificare a mano:
-- cambiare la specifica nello script e rigenerare.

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

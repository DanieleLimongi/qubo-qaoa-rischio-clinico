-- Mortalita' della coorte, per l'esito composito (src/apply_composite_target.py).
--
-- Una riga per permanenza della coorte. La coorte si ricostruisce qui da icustays, come in src/build_cohort.py e in
-- sql/44-48: permanenze con tutti i campi e lunghe almeno 24 ore (los >= 1), 74.829 permanenze. Non usa tabelle
-- caricate e non crea tabelle: eseguire, scaricare in CSV (file locale) e salvare come data/raw/icu_cohort_mortality.csv.
--
-- Colonne:
--   subject_id, hadm_id, stay_id
--   target_los_only   esito della sola durata: 1 se la permanenza in terapia intensiva supera 72 ore (los > 3)
--   deathtime         ora del decesso in ospedale (admissions.deathtime); vuota se il paziente non muore nel ricovero
--   hours_to_death    ore dall'ingresso in terapia intensiva al decesso
--   died_in_icu       1 se il decesso avviene prima dell'uscita dalla terapia intensiva
--   died_within_72h   1 se il decesso avviene meno di 72 ore dopo l'ingresso in terapia intensiva
--
-- Scritta il 01/12/2026 dalle colonne dell'esportazione usata nella tesi, la cui interrogazione non era stata salvata:
-- eseguita su BigQuery il 01/12/2026, rida' lo stesso file (74.829 righe, 8.921 decessi, nessun valore diverso;
-- confronto con reports/revisione_20261201/confronta_mortalita.py).

WITH co AS (
  SELECT subject_id, hadm_id, stay_id,
         CAST(intime AS DATETIME) AS intime,
         CAST(outtime AS DATETIME) AS outtime,
         IF(los > 3, 1, 0) AS target_los_only
  FROM `physionet-data.mimiciv_3_1_icu.icustays`
  WHERE subject_id IS NOT NULL AND hadm_id IS NOT NULL AND stay_id IS NOT NULL
    AND intime IS NOT NULL AND outtime IS NOT NULL AND los IS NOT NULL
    AND los >= 1
)
SELECT
  co.subject_id,
  co.hadm_id,
  co.stay_id,
  co.target_los_only,
  CAST(ad.deathtime AS DATETIME) AS deathtime,
  DATETIME_DIFF(CAST(ad.deathtime AS DATETIME), co.intime, SECOND) / 3600 AS hours_to_death,
  IF(ad.deathtime IS NOT NULL AND CAST(ad.deathtime AS DATETIME) <= co.outtime, 1, 0) AS died_in_icu,
  IF(ad.deathtime IS NOT NULL
       AND DATETIME_DIFF(CAST(ad.deathtime AS DATETIME), co.intime, SECOND) < 72 * 3600,
     1, 0) AS died_within_72h
FROM co
LEFT JOIN `physionet-data.mimiciv_3_1_hosp.admissions` AS ad
  ON ad.hadm_id = co.hadm_id
ORDER BY co.stay_id;

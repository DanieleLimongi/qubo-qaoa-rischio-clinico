-- Generata da src/build_categorical_spec.py. Non modificare a mano:
-- cambiare le mappe nello script e rigenerare.

-- Parametri CATEGORICI del pool v4: STAGING, finestra [intime, intime + 24h).
--
-- Una sola scansione di chartevents per i 22 codici, valore testuale
-- ripulito dagli spazi, orario conservato. Si esegue una volta: le mappe di
-- gravita' si applicano dopo, in sql/17, senza riscansionare.
--
-- COSTO: una scansione di chartevents, come sql/10_chart_staging_24h.sql.

CREATE OR REPLACE TABLE `tesi-503322.thesis_mimic.cat_staging_24h` AS
SELECT
  ce.stay_id,
  ce.itemid,
  CAST(ce.charttime AS DATETIME) AS charttime,
  TRIM(ce.value) AS value
FROM `physionet-data.mimiciv_3_1_icu.chartevents` AS ce
INNER JOIN `tesi-503322.thesis_mimic.icu_cohort` AS co ON ce.stay_id = co.stay_id
WHERE ce.itemid IN (220048, 223907, 223934, 223935, 223936, 223943, 223947, 223948, 223951, 223986, 223987, 223988, 223989, 223991, 224004, 224308, 224733, 224862, 226732, 227121, 227288, 228332)
  AND ce.value IS NOT NULL
  AND CAST(ce.charttime AS DATETIME) >= CAST(co.intime AS DATETIME)
  AND CAST(ce.charttime AS DATETIME) <
      DATETIME_ADD(CAST(co.intime AS DATETIME), INTERVAL 24 HOUR);

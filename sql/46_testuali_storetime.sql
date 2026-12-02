-- Rifacimento con storetime (25/11/2026, punto 03 della revisione): stessa query di
-- sql/21_lasso_grezzo_60_testuali.sql con due sole differenze: un valore conta solo se e' anche registrato
-- in cartella entro l'ora 24 (storetime < ingresso + 24 h; storetime mancante = non disponibile), e la coorte
-- si ricostruisce da icustays (la tabella icu_cohort non c'e' piu'; 74.829 permanenze, come sql/40-45).
-- Restano tutti i 60 codici, cosi' il file ha le stesse colonne: Nares L e Nares R, sotto l'80% con
-- storetime (sql/44), si tolgono in Python con la regola 2.
-- Uscita circa 90 MB: salvare come Download/testuali_storetime.csv.
--
-- Esperimento esplorativo: LASSO sul pool GREZZO dopo la sola R2, ramo
-- testuale. I 60 itemid testuali con copertura >= 80% (censimento
-- categorico), nessuna altra regola applicata. Per ogni itemid, l'elenco dei
-- valori distinti registrati nella finestra [intime, intime + 24h), separati
-- da '|'. La trasformazione in colonne si/no si fa in Python sul solo
-- training. Una riga per stay. Non crea tabelle.
--
-- Eseguire nella console BigQuery ed esportare il risultato in CSV.

WITH co AS (
  SELECT stay_id, CAST(intime AS DATETIME) AS t0,
         DATETIME_ADD(CAST(intime AS DATETIME), INTERVAL 24 HOUR) AS t1
  FROM `physionet-data.mimiciv_3_1_icu.icustays`
  WHERE subject_id IS NOT NULL AND hadm_id IS NOT NULL AND stay_id IS NOT NULL
    AND intime IS NOT NULL AND outtime IS NOT NULL AND los IS NOT NULL
    AND los >= 1
),
ev AS (
  SELECT ce.stay_id, ce.itemid, REPLACE(TRIM(ce.value), '|', '/') AS value
  FROM `physionet-data.mimiciv_3_1_icu.chartevents` AS ce
  INNER JOIN co ON ce.stay_id = co.stay_id
  WHERE ce.itemid IN (220001, 220048, 223781, 223783, 223792, 223794, 223907, 223934, 223935, 223943, 223947, 223951, 223976, 223979, 223982, 223983, 223986, 223987, 223988, 223989, 223991, 223999, 224000, 224001, 224003, 224004, 224015, 224016, 224023, 224026, 224027, 224028, 224031, 224072, 224073, 224076, 224077, 224079, 224080, 224082, 224086, 224089, 224093, 224308, 224642, 224650, 224733, 224767, 224769, 224771, 224773, 224860, 224876, 224879, 226732, 227121, 227240, 227288, 227944, 227969)
    AND ce.value IS NOT NULL AND TRIM(ce.value) != ''
    AND CAST(ce.charttime AS DATETIME) >= co.t0
    AND CAST(ce.charttime AS DATETIME) <  co.t1
    AND CAST(ce.storetime AS DATETIME) <  co.t1
)
SELECT co.stay_id,
  STRING_AGG(DISTINCT IF(itemid = 220001, value, NULL), '|' ORDER BY IF(itemid = 220001, value, NULL)) AS txt_220001,
  STRING_AGG(DISTINCT IF(itemid = 220048, value, NULL), '|' ORDER BY IF(itemid = 220048, value, NULL)) AS txt_220048,
  STRING_AGG(DISTINCT IF(itemid = 223781, value, NULL), '|' ORDER BY IF(itemid = 223781, value, NULL)) AS txt_223781,
  STRING_AGG(DISTINCT IF(itemid = 223783, value, NULL), '|' ORDER BY IF(itemid = 223783, value, NULL)) AS txt_223783,
  STRING_AGG(DISTINCT IF(itemid = 223792, value, NULL), '|' ORDER BY IF(itemid = 223792, value, NULL)) AS txt_223792,
  STRING_AGG(DISTINCT IF(itemid = 223794, value, NULL), '|' ORDER BY IF(itemid = 223794, value, NULL)) AS txt_223794,
  STRING_AGG(DISTINCT IF(itemid = 223907, value, NULL), '|' ORDER BY IF(itemid = 223907, value, NULL)) AS txt_223907,
  STRING_AGG(DISTINCT IF(itemid = 223934, value, NULL), '|' ORDER BY IF(itemid = 223934, value, NULL)) AS txt_223934,
  STRING_AGG(DISTINCT IF(itemid = 223935, value, NULL), '|' ORDER BY IF(itemid = 223935, value, NULL)) AS txt_223935,
  STRING_AGG(DISTINCT IF(itemid = 223943, value, NULL), '|' ORDER BY IF(itemid = 223943, value, NULL)) AS txt_223943,
  STRING_AGG(DISTINCT IF(itemid = 223947, value, NULL), '|' ORDER BY IF(itemid = 223947, value, NULL)) AS txt_223947,
  STRING_AGG(DISTINCT IF(itemid = 223951, value, NULL), '|' ORDER BY IF(itemid = 223951, value, NULL)) AS txt_223951,
  STRING_AGG(DISTINCT IF(itemid = 223976, value, NULL), '|' ORDER BY IF(itemid = 223976, value, NULL)) AS txt_223976,
  STRING_AGG(DISTINCT IF(itemid = 223979, value, NULL), '|' ORDER BY IF(itemid = 223979, value, NULL)) AS txt_223979,
  STRING_AGG(DISTINCT IF(itemid = 223982, value, NULL), '|' ORDER BY IF(itemid = 223982, value, NULL)) AS txt_223982,
  STRING_AGG(DISTINCT IF(itemid = 223983, value, NULL), '|' ORDER BY IF(itemid = 223983, value, NULL)) AS txt_223983,
  STRING_AGG(DISTINCT IF(itemid = 223986, value, NULL), '|' ORDER BY IF(itemid = 223986, value, NULL)) AS txt_223986,
  STRING_AGG(DISTINCT IF(itemid = 223987, value, NULL), '|' ORDER BY IF(itemid = 223987, value, NULL)) AS txt_223987,
  STRING_AGG(DISTINCT IF(itemid = 223988, value, NULL), '|' ORDER BY IF(itemid = 223988, value, NULL)) AS txt_223988,
  STRING_AGG(DISTINCT IF(itemid = 223989, value, NULL), '|' ORDER BY IF(itemid = 223989, value, NULL)) AS txt_223989,
  STRING_AGG(DISTINCT IF(itemid = 223991, value, NULL), '|' ORDER BY IF(itemid = 223991, value, NULL)) AS txt_223991,
  STRING_AGG(DISTINCT IF(itemid = 223999, value, NULL), '|' ORDER BY IF(itemid = 223999, value, NULL)) AS txt_223999,
  STRING_AGG(DISTINCT IF(itemid = 224000, value, NULL), '|' ORDER BY IF(itemid = 224000, value, NULL)) AS txt_224000,
  STRING_AGG(DISTINCT IF(itemid = 224001, value, NULL), '|' ORDER BY IF(itemid = 224001, value, NULL)) AS txt_224001,
  STRING_AGG(DISTINCT IF(itemid = 224003, value, NULL), '|' ORDER BY IF(itemid = 224003, value, NULL)) AS txt_224003,
  STRING_AGG(DISTINCT IF(itemid = 224004, value, NULL), '|' ORDER BY IF(itemid = 224004, value, NULL)) AS txt_224004,
  STRING_AGG(DISTINCT IF(itemid = 224015, value, NULL), '|' ORDER BY IF(itemid = 224015, value, NULL)) AS txt_224015,
  STRING_AGG(DISTINCT IF(itemid = 224016, value, NULL), '|' ORDER BY IF(itemid = 224016, value, NULL)) AS txt_224016,
  STRING_AGG(DISTINCT IF(itemid = 224023, value, NULL), '|' ORDER BY IF(itemid = 224023, value, NULL)) AS txt_224023,
  STRING_AGG(DISTINCT IF(itemid = 224026, value, NULL), '|' ORDER BY IF(itemid = 224026, value, NULL)) AS txt_224026,
  STRING_AGG(DISTINCT IF(itemid = 224027, value, NULL), '|' ORDER BY IF(itemid = 224027, value, NULL)) AS txt_224027,
  STRING_AGG(DISTINCT IF(itemid = 224028, value, NULL), '|' ORDER BY IF(itemid = 224028, value, NULL)) AS txt_224028,
  STRING_AGG(DISTINCT IF(itemid = 224031, value, NULL), '|' ORDER BY IF(itemid = 224031, value, NULL)) AS txt_224031,
  STRING_AGG(DISTINCT IF(itemid = 224072, value, NULL), '|' ORDER BY IF(itemid = 224072, value, NULL)) AS txt_224072,
  STRING_AGG(DISTINCT IF(itemid = 224073, value, NULL), '|' ORDER BY IF(itemid = 224073, value, NULL)) AS txt_224073,
  STRING_AGG(DISTINCT IF(itemid = 224076, value, NULL), '|' ORDER BY IF(itemid = 224076, value, NULL)) AS txt_224076,
  STRING_AGG(DISTINCT IF(itemid = 224077, value, NULL), '|' ORDER BY IF(itemid = 224077, value, NULL)) AS txt_224077,
  STRING_AGG(DISTINCT IF(itemid = 224079, value, NULL), '|' ORDER BY IF(itemid = 224079, value, NULL)) AS txt_224079,
  STRING_AGG(DISTINCT IF(itemid = 224080, value, NULL), '|' ORDER BY IF(itemid = 224080, value, NULL)) AS txt_224080,
  STRING_AGG(DISTINCT IF(itemid = 224082, value, NULL), '|' ORDER BY IF(itemid = 224082, value, NULL)) AS txt_224082,
  STRING_AGG(DISTINCT IF(itemid = 224086, value, NULL), '|' ORDER BY IF(itemid = 224086, value, NULL)) AS txt_224086,
  STRING_AGG(DISTINCT IF(itemid = 224089, value, NULL), '|' ORDER BY IF(itemid = 224089, value, NULL)) AS txt_224089,
  STRING_AGG(DISTINCT IF(itemid = 224093, value, NULL), '|' ORDER BY IF(itemid = 224093, value, NULL)) AS txt_224093,
  STRING_AGG(DISTINCT IF(itemid = 224308, value, NULL), '|' ORDER BY IF(itemid = 224308, value, NULL)) AS txt_224308,
  STRING_AGG(DISTINCT IF(itemid = 224642, value, NULL), '|' ORDER BY IF(itemid = 224642, value, NULL)) AS txt_224642,
  STRING_AGG(DISTINCT IF(itemid = 224650, value, NULL), '|' ORDER BY IF(itemid = 224650, value, NULL)) AS txt_224650,
  STRING_AGG(DISTINCT IF(itemid = 224733, value, NULL), '|' ORDER BY IF(itemid = 224733, value, NULL)) AS txt_224733,
  STRING_AGG(DISTINCT IF(itemid = 224767, value, NULL), '|' ORDER BY IF(itemid = 224767, value, NULL)) AS txt_224767,
  STRING_AGG(DISTINCT IF(itemid = 224769, value, NULL), '|' ORDER BY IF(itemid = 224769, value, NULL)) AS txt_224769,
  STRING_AGG(DISTINCT IF(itemid = 224771, value, NULL), '|' ORDER BY IF(itemid = 224771, value, NULL)) AS txt_224771,
  STRING_AGG(DISTINCT IF(itemid = 224773, value, NULL), '|' ORDER BY IF(itemid = 224773, value, NULL)) AS txt_224773,
  STRING_AGG(DISTINCT IF(itemid = 224860, value, NULL), '|' ORDER BY IF(itemid = 224860, value, NULL)) AS txt_224860,
  STRING_AGG(DISTINCT IF(itemid = 224876, value, NULL), '|' ORDER BY IF(itemid = 224876, value, NULL)) AS txt_224876,
  STRING_AGG(DISTINCT IF(itemid = 224879, value, NULL), '|' ORDER BY IF(itemid = 224879, value, NULL)) AS txt_224879,
  STRING_AGG(DISTINCT IF(itemid = 226732, value, NULL), '|' ORDER BY IF(itemid = 226732, value, NULL)) AS txt_226732,
  STRING_AGG(DISTINCT IF(itemid = 227121, value, NULL), '|' ORDER BY IF(itemid = 227121, value, NULL)) AS txt_227121,
  STRING_AGG(DISTINCT IF(itemid = 227240, value, NULL), '|' ORDER BY IF(itemid = 227240, value, NULL)) AS txt_227240,
  STRING_AGG(DISTINCT IF(itemid = 227288, value, NULL), '|' ORDER BY IF(itemid = 227288, value, NULL)) AS txt_227288,
  STRING_AGG(DISTINCT IF(itemid = 227944, value, NULL), '|' ORDER BY IF(itemid = 227944, value, NULL)) AS txt_227944,
  STRING_AGG(DISTINCT IF(itemid = 227969, value, NULL), '|' ORDER BY IF(itemid = 227969, value, NULL)) AS txt_227969
FROM co
LEFT JOIN ev USING (stay_id)
GROUP BY co.stay_id
ORDER BY co.stay_id;

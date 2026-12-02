# Microservizio 4: valutazione della qualita' dei risultati. Le versioni delle
# librerie sono quelle dell'ambiente del progetto, cosi' le AUC sono le stesse.
FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY valuta.py app.py ./

# I dati non stanno nell'immagine: arrivano da una cartella montata in /dati.
ENV CARTELLA_DATI=/dati SEME_PARTI=2026
EXPOSE 8000
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]

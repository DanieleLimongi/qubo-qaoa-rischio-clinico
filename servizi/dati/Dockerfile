# Microservizio 5: dati. Le versioni delle librerie sono quelle degli altri servizi, cosi' le tabelle scritte qui
# si rileggono identiche nel LASSO, nel QUBO e nella valutazione.
FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY carica.py app.py ./

# I dataset non stanno nell'immagine: vivono nella cartella montata in /dati, l'unica che questo servizio scrive.
ENV CARTELLA_DATI=/dati LIMITE_MB=200
EXPOSE 8000
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]

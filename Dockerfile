FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# copy the app files explicitly, but do NOT forget one: oai.py was missing and
# /oai 500'd in production while working locally.
COPY app.py oai.py PROVENANCE.md voc.sqlite ./
ENV PORT=8080
CMD exec uvicorn app:app --host 0.0.0.0 --port $PORT --workers 2

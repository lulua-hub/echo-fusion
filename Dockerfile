FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY server.py planner.py ledger.py diagnosis.py ingest.py brain.py trends6.py trends.html ./
COPY static/ static/
COPY samples/ samples/
USER 65534:65534
EXPOSE 8778
CMD ["python","-m","uvicorn","server:app","--host","0.0.0.0","--port","8778","--no-access-log"]

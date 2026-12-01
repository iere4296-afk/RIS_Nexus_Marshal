FROM python:3.12-slim

WORKDIR /app

COPY pyproject.toml ./
COPY app ./app
COPY migrations ./migrations
COPY alembic.ini ./
COPY ruff.toml ./

RUN pip install --no-cache-dir .

EXPOSE 8000

CMD ["sh", "-c", "alembic upgrade head && if [ \"$RIS_SEED_DEMO\" = \"1\" ]; then python -m app.seeds.seed_demo || true; fi && uvicorn app.main:app --host 0.0.0.0 --port 8000"]

FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    HOME=/tmp

WORKDIR /app

COPY pyproject.toml alembic.ini ./
COPY app ./app
COPY alembic ./alembic
COPY scripts ./scripts
RUN python -m pip install --no-cache-dir --upgrade "pip>=26.2,<27" \
    && pip install --no-cache-dir . \
    && groupadd --system --gid 10001 travelmind \
    && useradd --system --uid 10001 --gid travelmind --home-dir /tmp travelmind

USER travelmind
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/ready', timeout=3).read()"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

FROM runtime AS development

USER root
RUN pip install --no-cache-dir ".[dev]"
COPY tests ./tests
USER travelmind
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]

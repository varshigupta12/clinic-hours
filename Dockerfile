FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.15 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project && useradd --create-home clinic
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
COPY clinic_hours/ clinic_hours/
COPY migrations/ migrations/
COPY .streamlit/config.toml .streamlit/config.toml
COPY app.py alembic.ini ./
USER clinic
EXPOSE 8501
CMD ["streamlit","run","app.py","--server.address=0.0.0.0"]

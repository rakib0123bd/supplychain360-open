# NOTE: this image definition has not been built in the development environment (see docs/limitations.md).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir ".[postgres]"

COPY app ./app
COPY data ./data

EXPOSE 8000 8501
# API by default. For the dashboard: docker run ... streamlit run app/streamlit_app.py --server.address 0.0.0.0
CMD ["uvicorn", "supplychain360.api:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]

# One image serves both the API and the dashboard; the start command selects which.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    CHURN_ARTIFACT_DIR=/app/deploy/artifacts
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY deploy/constraints.txt ./deploy/constraints.txt
RUN pip install -c deploy/constraints.txt . xgboost-cpu
COPY .streamlit ./.streamlit
COPY app ./app
COPY deploy ./deploy
RUN useradd --create-home appuser
USER appuser
EXPOSE 8000
# Default: API. Dashboard: set the command to `dashboard` (see deploy/start.sh).
ENTRYPOINT ["sh", "deploy/start.sh"]
CMD ["api"]

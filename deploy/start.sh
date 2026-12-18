#!/bin/sh
# Usage: start.sh api|dashboard. Hosting platforms inject $PORT.
set -e
case "$1" in
  api)
    exec uvicorn churn_capstone.api:app --host 0.0.0.0 --port "${PORT:-8000}" ;;
  dashboard)
    exec streamlit run app/streamlit_app.py --server.address 0.0.0.0 \
      --server.port "${PORT:-8501}" --server.headless true --browser.gatherUsageStats false ;;
  *)
    echo "usage: start.sh api|dashboard" >&2; exit 2 ;;
esac

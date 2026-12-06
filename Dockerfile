# Excel Automation Copilot: app image (offline at run time; no LLM, no network calls)
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dependencies first, so code changes do not reinstall packages
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

# Run as a non-root user; saved workflows live in /app/workflows (mounted by docker-compose)
RUN useradd --create-home --uid 10001 appuser \
 && mkdir -p /app/workflows \
 && chown appuser /app/workflows
USER appuser

EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=4)"

CMD ["python", "-m", "streamlit", "run", "streamlit_app.py", \
     "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]

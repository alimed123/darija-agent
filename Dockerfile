# Web UI image. Works as a Hugging Face Docker Space (port 7860, uid 1000) or anywhere else.
#   docker build -t darija-agent .
#   docker run -p 7860:7860 -e GEMINI_API_KEY=... darija-agent
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=7860

RUN useradd --create-home --uid 1000 app
WORKDIR /home/app/src

COPY --chown=app:app pyproject.toml README.md LICENSE ./
COPY --chown=app:app src ./src
RUN pip install ".[web]"

USER app
EXPOSE 7860
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request,os;urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/api/health')"
CMD ["sh", "-c", "uvicorn darija_agent.web.app:app_from_env --factory --host 0.0.0.0 --port ${PORT}"]

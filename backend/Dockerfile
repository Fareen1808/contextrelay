FROM python:3.12-slim
WORKDIR /app/backend

ARG INSTALL_NEURAL=false
ARG INSTALL_SHARE_BROWSER=false
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/playwright
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
COPY backend/requirements*.txt ./
RUN if [ "$INSTALL_NEURAL" = "true" ]; then \
      pip install --no-cache-dir torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu && \
      pip install --no-cache-dir -r requirements-neural.txt; \
    else pip install --no-cache-dir -r requirements.txt; fi
RUN if [ "$INSTALL_SHARE_BROWSER" = "true" ]; then \
      pip install --no-cache-dir -r requirements-browser.txt && \
      python -m playwright install --with-deps chromium; fi
COPY backend/app ./app
COPY datasets/samples /app/datasets/samples
COPY datasets/development /app/datasets/development
COPY datasets/evaluation /app/datasets/evaluation
COPY datasets/long-development /app/datasets/long-development
COPY datasets/long-evaluation /app/datasets/long-evaluation
COPY datasets/reports /app/datasets/reports
ENV RELAY_DATA_DIR=/app/data TIKTOKEN_CACHE_DIR=/app/data/tokenizer HF_HOME=/app/data/huggingface
RUN groupadd --gid 10001 relay && useradd --uid 10001 --gid relay --create-home relay \
    && install -d -o relay -g relay -m 0700 /app/data
ARG RELAY_RUNTIME_USER=root
USER ${RELAY_RUNTIME_USER}
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-access-log", "--no-proxy-headers", "--limit-concurrency", "32"]

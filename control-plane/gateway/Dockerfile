# coder-gateway: the control plane's AI gateway (LiteLLM proxy) for Railway.
# Config (models, prices, logging) is baked in from config.yaml; secrets come
# from the service's environment: YDC_API_KEY, LITELLM_MASTER_KEY,
# LITELLM_SALT_KEY, DATABASE_URL (the gateway's own Postgres).
#
# Pinned by digest: LiteLLM 1.110.4 (ghcr.io/berriai/litellm-database:main-stable
# as of 2026-11-29), the version the template's key and budget calls were tested on.
FROM ghcr.io/berriai/litellm-database@sha256:d8cd8c5b8bde7e3959b22f5adbd5492d5a12be143173ebb1c7a4f30d07028005

COPY config.yaml hooks.py /app/

EXPOSE 4000
CMD ["--config", "/app/config.yaml", "--port", "4000"]

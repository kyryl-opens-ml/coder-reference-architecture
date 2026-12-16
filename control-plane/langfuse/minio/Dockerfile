# The blob store Langfuse writes raw trace events to (S3 API), on Railway.
#
# Langfuse v3 needs an S3-compatible bucket. This is MinIO with the bucket
# created on start, as in Langfuse's own docker-compose (same image, pinned by
# digest here). Private network only: the service gets no public domain.
# Data lives on the Railway volume mounted at /data, which is root-owned, so
# the server runs as root inside its container.
#
#   MINIO_ROOT_USER / MINIO_ROOT_PASSWORD   set on the Railway service
FROM cgr.dev/chainguard/minio@sha256:fdbc0d5b977a24ad86a8525f49c6bec64fe869742f92b9009957e67f80729ae4

USER root
ENTRYPOINT ["sh", "-c", "mkdir -p /data/langfuse && exec minio server --address ':9000' --console-address ':9001' /data"]

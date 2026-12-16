# coder: the Coder server, the control plane's front door.
#
# Workspaces do not run here. The template provisions each one as a Modal
# Sandbox, so this image carries three things: the Coder server (its
# provisioner is built in), Terraform for that provisioner, and the Modal
# client that the template's local-exec scripts call.
#
# The three versions are pinned, the two downloaded archives are checked
# against the checksum their publisher printed for them, and the build fails
# if what was installed is not the version asked for. What still moves between
# two builds (the base image's packages, the Modal client's own dependencies)
# is listed in docs/deploy.md, "Not pinned".
FROM ubuntu:24.04

ARG CODER_VERSION=2.39.4
ARG TERRAFORM_VERSION=1.9.8
# 1.6.4 is the first Modal client with Sandbox.create(runtime="vm"), which the
# template uses to run Docker inside a workspace.
ARG MODAL_VERSION=1.6.4

# SHA-256 of each archive, from coder_<version>_checksums.txt on the Coder
# release and terraform_<version>_SHA256SUMS on releases.hashicorp.com. Moving
# a version means moving its two checksums with it.
ARG CODER_SHA256_AMD64=b6ea29c51854447e7534b43ab19eccd37e3ce1f66393a67c4ac4257f7bdff7bf
ARG CODER_SHA256_ARM64=884385b1fc5dd5caad8ba7568c6395bfddf8f74a6fb9015a410a2f9851a3b2cf
ARG TERRAFORM_SHA256_AMD64=186e0145f5e5f2eb97cbd785bc78f21bae4ef15119349f6ad4fa535b83b10df8
ARG TERRAFORM_SHA256_ARM64=f85868798834558239f6148834884008f2722548f84034c9b0f62934b2d73ebb

# A failed download in the middle of a pipe fails the build.
SHELL ["/bin/bash", "-euo", "pipefail", "-c"]

RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates curl git unzip python3 python3-pip \
    && rm -rf /var/lib/apt/lists/*

RUN arch="$(dpkg --print-architecture)"; \
    case "$arch" in \
      amd64) sum="$CODER_SHA256_AMD64" ;; \
      arm64) sum="$CODER_SHA256_ARM64" ;; \
      *) echo "no Coder checksum for $arch" >&2; exit 1 ;; \
    esac; \
    curl -fsSLo /tmp/coder.tar.gz \
      "https://github.com/coder/coder/releases/download/v${CODER_VERSION}/coder_${CODER_VERSION}_linux_${arch}.tar.gz"; \
    echo "${sum}  /tmp/coder.tar.gz" | sha256sum -c -; \
    mkdir /tmp/coder && tar -xzf /tmp/coder.tar.gz -C /tmp/coder; \
    install -m 0755 /tmp/coder/coder /usr/local/bin/coder; \
    rm -rf /tmp/coder /tmp/coder.tar.gz; \
    coder version | grep -F "v${CODER_VERSION}"

RUN arch="$(dpkg --print-architecture)"; \
    case "$arch" in \
      amd64) sum="$TERRAFORM_SHA256_AMD64" ;; \
      arm64) sum="$TERRAFORM_SHA256_ARM64" ;; \
      *) echo "no Terraform checksum for $arch" >&2; exit 1 ;; \
    esac; \
    curl -fsSLo /tmp/terraform.zip \
      "https://releases.hashicorp.com/terraform/${TERRAFORM_VERSION}/terraform_${TERRAFORM_VERSION}_linux_${arch}.zip"; \
    echo "${sum}  /tmp/terraform.zip" | sha256sum -c -; \
    unzip -q /tmp/terraform.zip terraform -d /usr/local/bin; \
    rm /tmp/terraform.zip; \
    terraform version | grep -F "v${TERRAFORM_VERSION}"

RUN pip3 install --no-cache-dir --break-system-packages "modal==${MODAL_VERSION}"; \
    python3 -c "import modal, sys; print('modal', modal.__version__); sys.exit(modal.__version__ != '${MODAL_VERSION}')"

COPY entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod 0755 /usr/local/bin/entrypoint.sh \
    && useradd --create-home --uid 10001 --shell /usr/sbin/nologin coder

USER coder
WORKDIR /home/coder

# Coder's built-in GitHub sign-in is off: on this deployment an operator makes
# each account (scripts/access.py). A variable of the same name on the service
# overrides either line.
ENV CODER_HTTP_ADDRESS=0.0.0.0:8080 \
    CODER_OAUTH2_GITHUB_DEFAULT_PROVIDER_ENABLE=false
EXPOSE 8080

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]

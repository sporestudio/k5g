# syntax=docker/dockerfile:1
#
# vault-bootstrap: dependencies installed from poetry.lock, the package from
# a wheel. Poetry stays in the build stage.

# Base image pinned by digest, the same one as images/pyhss.
ARG PYTHON_IMAGE=python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

FROM ${PYTHON_IMAGE} AS build

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    POETRY_VERSION=2.4.1

RUN python3 -m venv /opt/poetry \
 && /opt/poetry/bin/pip install "poetry==${POETRY_VERSION}" \
 && python3 -m venv /opt/venv

WORKDIR /src
COPY pyproject.toml poetry.lock README.md ./
# Runtime dependencies at the locked versions, into /opt/venv (the active
# virtualenv), without the project itself.
RUN VIRTUAL_ENV=/opt/venv /opt/poetry/bin/poetry install --only main --no-root --no-interaction

COPY src ./src
RUN /opt/poetry/bin/poetry build --format wheel --no-interaction \
 && /opt/venv/bin/pip install --no-deps dist/*.whl

FROM ${PYTHON_IMAGE}

ARG IMAGE_VERSION

LABEL org.opencontainers.image.title="vault-bootstrap" \
      org.opencontainers.image.description="Lab-only reconcile loop that initializes, unseals and configures Vault" \
      org.opencontainers.image.version="${IMAGE_VERSION}" \
      org.opencontainers.image.source="https://github.com/sporestudio/k5g" \
      org.opencontainers.image.licenses="MIT"

RUN useradd --system --uid 10001 --user-group --no-create-home --shell /usr/sbin/nologin vault-bootstrap

COPY --from=build /opt/venv /opt/venv

ENV PATH=/opt/venv/bin:${PATH} \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

USER 10001:10001

# /healthz and /readyz.
EXPOSE 8080

ENTRYPOINT ["vault-bootstrap"]

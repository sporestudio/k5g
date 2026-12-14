# syntax=docker/dockerfile:1
#
# PyHSS, built from an upstream release tag. See README.md for why we build
# it instead of using an upstream image.

# Base image pinned by digest: a tag can be moved, a digest cannot.
ARG PYTHON_IMAGE=python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

# ---------------------------------------------------------------------------
# Stage 1: the upstream source, at the commit the release tag points to.
# ---------------------------------------------------------------------------
FROM ${PYTHON_IMAGE} AS source

ARG PYHSS_VERSION=2.0.2
# Tags can be moved; the build fails if this one no longer points here.
ARG PYHSS_COMMIT=c2ac03b66dd0d64c5fb69ddaed7c9e04c600218f

# Build-only tools: they never reach the final image, so their exact
# versions do not matter (hadolint DL3008).
# hadolint ignore=DL3008
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates git \
 && rm -rf /var/lib/apt/lists/*

RUN git clone --quiet --depth 1 --branch "${PYHSS_VERSION}" https://github.com/pyhss/pyhss.git /src \
 && test "$(git -C /src rev-parse HEAD)" = "${PYHSS_COMMIT}" \
 && rm -rf /src/.git /src/.github /src/debian /src/docker /src/docs /src/systemd /src/tests

# ---------------------------------------------------------------------------
# Stage 2: the Python dependencies, compiled into a virtualenv.
# ---------------------------------------------------------------------------
FROM ${PYTHON_IMAGE} AS build

# Compilers and headers for pysctp and mysqlclient (build-only, DL3008 as
# above).
# hadolint ignore=DL3008
RUN apt-get update \
 && apt-get install -y --no-install-recommends gcc libc6-dev libmariadb-dev libsctp-dev pkg-config \
 && rm -rf /var/lib/apt/lists/*

COPY --from=source /src/requirements.txt /tmp/requirements.txt
COPY constraints.txt /tmp/constraints.txt

# requirements.txt leaves some packages unpinned; constraints.txt pins every
# package, transitive ones included, so two builds install the same code.
# mysqlclient is missing upstream: without it SQLAlchemy cannot open the
# mysql:// URL that PyHSS builds for db_type: mysql.
RUN python3 -m venv /opt/venv \
 && /opt/venv/bin/pip install --no-cache-dir --disable-pip-version-check \
      -r /tmp/requirements.txt -c /tmp/constraints.txt mysqlclient

# ---------------------------------------------------------------------------
# Stage 3: runtime. No compilers, no git, non-root.
# ---------------------------------------------------------------------------
FROM ${PYTHON_IMAGE}

ARG PYHSS_VERSION=2.0.2
ARG IMAGE_VERSION

LABEL org.opencontainers.image.title="pyhss" \
      org.opencontainers.image.description="PyHSS ${PYHSS_VERSION} for the k5g lab" \
      org.opencontainers.image.version="${IMAGE_VERSION}" \
      org.opencontainers.image.source="https://github.com/sporestudio/k5g" \
      org.opencontainers.image.url="https://github.com/pyhss/pyhss" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later"

# Shared libraries of the compiled modules. Their versions come with the
# pinned base image's Debian release (DL3008 as above).
# hadolint ignore=DL3008
RUN apt-get update \
 && apt-get install -y --no-install-recommends libmariadb3 libsctp1 \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --system --uid 10001 --user-group --home-dir /opt/pyhss --no-create-home pyhss

COPY --from=build /opt/venv /opt/venv
COPY --from=source /src /opt/pyhss

ENV PATH=/opt/venv/bin:${PATH} \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# The services add ../lib to sys.path, so they run from services/.
WORKDIR /opt/pyhss/services
USER 10001:10001

# Diameter, REST API, Prometheus metrics.
EXPOSE 3868 8080 9191

# The configuration is not baked in: mount it at /etc/pyhss/config.yaml,
# or set PYHSS_CONFIG. The service to run is the argument, for example
# hssService.py, diameterService.py, apiService.py or metricService.py.
ENTRYPOINT ["python3"]
CMD ["hssService.py"]

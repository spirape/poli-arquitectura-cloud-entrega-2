# Imagen única para las tres funciones. El pipeline la publica en Artifact
# Registry con un tag inmutable (sha del commit) y se despliega por digest.
#
# Build reproducible (Entrega 3):
#  - imagen base fijada por digest (Dependabot propone la actualización);
#  - dependencias exactas con hash (requirements.lock, generado desde
#    requirements.txt con `uv pip compile --generate-hashes`); pip rechaza
#    cualquier paquete cuyo hash no coincida.
FROM python:3.15-slim@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
# Parches de seguridad del sistema base (Trivy bloqueó el build el 8-dic-2026
# por CVE HIGH de openssl y zstd ya corregidos en Debian, aún no publicados
# en la imagen oficial). Se aplican solo las actualizaciones de seguridad.
RUN apt-get update \
 && apt-get install -y --no-install-recommends --only-upgrade \
      openssl libssl3t64 openssl-provider-legacy libzstd1 \
 && rm -rf /var/lib/apt/lists/*
COPY requirements.lock .
RUN pip install --require-hashes --no-deps -r requirements.lock
COPY *.py ./
# Usuario sin privilegios dentro del contenedor.
RUN useradd --uid 10001 --no-create-home app
USER 10001
# FUNCTION_TARGET la fija cada servicio de Cloud Run (recibir_novedad, ...).
CMD exec functions-framework --target="${FUNCTION_TARGET}" --port="${PORT:-8080}"

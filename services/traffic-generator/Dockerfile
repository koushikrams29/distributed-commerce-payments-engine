# syntax=docker/dockerfile:1
# Build from the repository root:
#   docker build -f services/traffic-generator/Dockerfile -t commerce/traffic-generator .

FROM python:3.11-slim-trixie AS build
ENV PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH

COPY services/traffic-generator/requirements.txt /tmp/requirements.txt
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -r /tmp/requirements.txt


FROM python:3.11-slim-trixie
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# The state volume is owned by this user: the named volume copies the
# directory's ownership from the image the first time it is mounted.
RUN useradd --system --uid 10001 --no-create-home app \
    && mkdir /data && chown app /data
WORKDIR /app
COPY --from=build /opt/venv /opt/venv
COPY services/traffic-generator/app ./app
USER app

CMD ["python", "-m", "app"]

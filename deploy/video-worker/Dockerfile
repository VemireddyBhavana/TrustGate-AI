FROM python:3.12.13-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TMPDIR=/tmp

WORKDIR /app
RUN apt-get update \
    && apt-get install --no-install-recommends -y ffmpeg ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /tmp/requirements.txt
RUN python -m pip install --no-cache-dir -r /tmp/requirements.txt

COPY app /app/app
RUN groupadd --gid 20000 trustgate-video \
    && useradd --uid 10001 --gid 20000 --no-create-home --shell /usr/sbin/nologin trustgate-video \
    && mkdir -p /tmp /var/lib/trustgate/video \
    && chmod 0700 /tmp \
    && chown 10001:20000 /var/lib/trustgate/video

USER 10001:20000
ENV PYTHONPATH=/app
ENTRYPOINT ["python", "-m", "app.analysis.video.worker"]

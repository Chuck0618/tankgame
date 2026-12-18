FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends g++ make curl zlib1g-dev \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY . .
# Source lives in /app; all writable runtime state lives in /instance.
ENV TANK_INSTANCE=/instance \
    TANK_HOST=0.0.0.0 \
    TANK_PORT=8000 \
    TANK_INSTALL_DEPS=0
RUN bash deploy/tank.sh install
VOLUME ["/instance"]
EXPOSE 8000
CMD ["bash", "deploy/tank.sh", "run"]

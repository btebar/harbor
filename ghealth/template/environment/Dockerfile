FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Deterministic per-trial health data, baked at dataset-build time from this task's
# SEED (see ../../build_dataset.py). This is the data the agent pulls through the mock
# Health API. The ground-truth answer key is deliberately NOT in the image — it is
# injected into /tests only at verify time, so the agent cannot read it.
COPY health_data.json /fixtures/health_data.json
COPY mock_health_api.py /opt/mock_health_api.py
COPY entrypoint.sh /opt/entrypoint.sh
RUN chmod +x /opt/entrypoint.sh

ENV HEALTH_FIXTURE=/fixtures/health_data.json
ENV HEALTH_API_BASE=http://localhost:8080
ENV PORT=8080

# Harbor supplies the container command (`sh -c "sleep infinity"`); the entrypoint
# starts the mock API in the background and then execs that command, so the API stays
# up for the whole trial while the container idles for agent/verifier exec sessions.
ENTRYPOINT ["/opt/entrypoint.sh"]

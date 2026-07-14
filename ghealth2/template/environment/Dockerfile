FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# The verifier grades free-text with an LLM-as-judge, called through litellm so JUDGE_MODEL
# can name any provider (gemini/…, anthropic/…, openai/…). The verifier runs inside THIS
# container (allow_internet=true in task.toml), so litellm must be importable here. Baked at
# build time — the agent-facing side never uses it, only tests/verify.py does.
RUN pip install --no-cache-dir "litellm>=1.0" "tenacity>=8.0"

WORKDIR /app

# Deterministic per-trial health data, baked at dataset-build time from this task's SEED
# (see ../../build_dataset.py). This is the data the agent pulls through the mock Health API.
# The ground-truth answer key + rubric are deliberately NOT in the image — they are injected
# into /tests only at verify time, so the agent cannot read them.
COPY health_data.json /fixtures/health_data.json
COPY mock_health_api.py /opt/mock_health_api.py
COPY entrypoint.sh /opt/entrypoint.sh
RUN chmod +x /opt/entrypoint.sh

ENV HEALTH_FIXTURE=/fixtures/health_data.json
ENV HEALTH_API_BASE=http://localhost:8080
ENV PORT=8080

# Harbor supplies the container command (`sh -c "sleep infinity"`); the entrypoint starts the
# mock API in the background and then execs that command, so the API stays up for the whole
# trial while the container idles for agent/verifier exec sessions.
ENTRYPOINT ["/opt/entrypoint.sh"]

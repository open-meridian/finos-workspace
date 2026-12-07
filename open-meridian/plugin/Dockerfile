# The plugin's image: the SDK's base for the release pyproject.toml pins, the
# wrapper, and FINOS Workspace's front end built beside it (web/, which
# open-meridian/ci/frontend.sh writes before an upload). Nothing else of
# upstream's is in it: no backend-api, no database, no Valkey, no agent.
ARG BASE=ghcr.io/open-meridian/plugin-python:0.38.0@sha256:cdbfc0b4e2ff6921539f451890ca73f57eb8dff73db2422e59a1c474ca68b623
FROM ${BASE}
WORKDIR /plugin
COPY . .
RUN test -s web/index.html && test -s web/NOTICES.txt && pip install --no-cache-dir .
USER 65532
CMD ["workspace"]

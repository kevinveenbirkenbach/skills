ARG INFINITO_ARTEFACT_BASE

FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS whisper

RUN apt-get update && apt-get install --yes --no-install-recommends build-essential cmake git && rm -rf /var/lib/apt/lists/*

RUN git clone --depth 1 --branch v1.9.5 https://github.com/ggml-org/whisper.cpp /src \
    && test "$(cd /src && git rev-parse HEAD)" = d1be6fde11ac6e0407606b4e42fe72d34add8037 \
    && cmake -S /src -B /build -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF -DGGML_OPENMP=OFF -DWHISPER_BUILD_TESTS=OFF \
    && cmake --build /build --config Release --target whisper-cli --parallel \
    && install -D --mode=0755 /build/bin/whisper-cli /out/whisper-cli

FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS whisper-archive

RUN apt-get update && apt-get install --yes --no-install-recommends build-essential cmake git && rm -rf /var/lib/apt/lists/*

ARG INFINITO_ARTEFACT_BASE
# hadolint ignore=DL3020
ADD --checksum=sha256:645445da884df6dbd52b30f82d7be7c01d1767c938714e477e786b88d529e9f4 \
    ${INFINITO_ARTEFACT_BASE:-https:/}/codeload.github.com/ggml-org/whisper.cpp/tar.gz/d1be6fde11ac6e0407606b4e42fe72d34add8037 \
    /whisper.cpp.tar.gz
RUN mkdir /src \
    && tar --extract --gzip --file /whisper.cpp.tar.gz --strip-components 1 --directory /src \
    && cmake -S /src -B /build -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF -DGGML_OPENMP=OFF -DWHISPER_BUILD_TESTS=OFF \
    && cmake --build /build --config Release --target whisper-cli --parallel \
    && install -D --mode=0755 /build/bin/whisper-cli /out/whisper-cli

FROM whisper${INFINITO_ARTEFACT_BASE:+-archive} AS whisper-cli

FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install --yes --no-install-recommends git openssl && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir --root-user-action=ignore --require-hashes --requirement /app/requirements.txt

COPY requirements-piper.txt /opt/piper/requirements.txt
RUN python3 -m venv --without-pip /opt/piper \
    && pip --python /opt/piper/bin/python install --no-cache-dir --root-user-action=ignore --require-hashes --only-binary=:all: --requirement /opt/piper/requirements.txt

ARG INFINITO_ARTEFACT_BASE
# hadolint ignore=DL3020
ADD --checksum=sha256:9127a559e11603f10b366d1a20ac7426826081dbc521de4c2420c57728d73f0f --chmod=0644 \
    ${INFINITO_ARTEFACT_BASE:-https:/}/huggingface.co/rhasspy/piper-voices/resolve/e7229f7d33a10e145e109b886d661984201ac3c4/en/en_US/libritts/high/en_US-libritts-high.onnx \
    /opt/voices/en_US-libritts-high.onnx
# hadolint ignore=DL3020
ADD --checksum=sha256:2efdc6d7f954588b8180132cbd9b8001933fdd00932c92bc92fd0d2028a9eb3d --chmod=0644 \
    ${INFINITO_ARTEFACT_BASE:-https:/}/huggingface.co/rhasspy/piper-voices/resolve/e7229f7d33a10e145e109b886d661984201ac3c4/en/en_US/libritts/high/en_US-libritts-high.onnx.json \
    /opt/voices/en_US-libritts-high.onnx.json
# hadolint ignore=DL3020
ADD --checksum=sha256:49c8fb02b65e6049d5fa6c04f81f53b867b5ec9540406812c643f177317f779f --chmod=0644 \
    ${INFINITO_ARTEFACT_BASE:-https:/}/huggingface.co/ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1/ggml-small-q8_0.bin \
    /opt/whisper/ggml-small-q8_0.bin
COPY --from=whisper-cli /out/whisper-cli /opt/whisper/whisper-cli
# ADD --chmod=0644 also gives the directories it creates mode 0644; without the search bit the non-root hub finds no voice and no whisper.cpp
RUN chmod 0755 /opt/voices /opt/whisper

COPY server.py health.py /app/
COPY kvb_orchestrator /app/kvb_orchestrator
COPY client/hub_limits.py client/git-grants.json client/rule_scopes.py client/shell_segments.py client/signing.py client/signing_env.py client/notes.py client/rowneed.py client/glyphs.py client/emoji-variation.json client/gh_calls.py client/rule_match.py client/passkey.py client/verifier.py client/pruning.py client/queue_live.py client/sandbox_paths.py client/filemarks.py client/commandpaths.py client/shown_files.py client/github_sources.py client/openproject_sources.py client/openproject_instances.py client/source_items.py client/pr_refs.py client/rules.py client/matrix_jobs.py client/channelitems.py client/hostkem.py client/hostkey.py client/principal_items.py client/prompts.py client/opscripts.py client/agentstart.py client/agentlines.py client/checkruns.py client/github_waits.py client/plainlog.py client/imageparts.py /app/client/
COPY templates /app/templates
COPY atlas /app/atlas
COPY poses /app/poses
COPY models /app/models
# fetch.py wrote its files 0600 before 2026-12-19, and COPY keeps that mode under root, which the non-root hub cannot read
COPY --chmod=0644 vendor /app/vendor
RUN find /app/vendor -type d -exec chmod 0755 {} + && python3 -I /app/vendor/fetch.py --check

USER 65534:65534
HEALTHCHECK CMD ["python3", "/app/health.py", "/state", "/scratch"]
ENTRYPOINT ["python3", "/app/server.py"]

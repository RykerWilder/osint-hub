# syntax=docker/dockerfile:1

# ---------------------------------------------------------------------------
# Stage 1 - install the OSINT tools, each one in its own virtual environment
# (so the dependencies of one tool never conflict with another's)
# ---------------------------------------------------------------------------
FROM python:3.14-slim AS builder

ENV UV_PYTHON_INSTALL_DIR=/opt/uv-python \
    UV_LINK_MODE=copy \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update \
 && apt-get install -y --no-install-recommends git curl build-essential pkg-config libxml2-dev libxslt1-dev libffi-dev libcairo2-dev \
 && rm -rf /var/lib/apt/lists/* \
 && pip install uv

# Maigret, Holehe and Ignorant: Python 3.12 managed by uv (best compatibility)
RUN uv python install 3.12
RUN uv venv --python 3.12 /opt/venvs/maigret  && uv pip install --python /opt/venvs/maigret/bin/python maigret
RUN uv venv --python 3.12 /opt/venvs/holehe   && uv pip install --python /opt/venvs/holehe/bin/python holehe
RUN uv venv --python 3.12 /opt/venvs/ignorant && uv pip install --python /opt/venvs/ignorant/bin/python ignorant

# Instaloader (Instagram): Python library in its own environment, used by backend/wrappers/instaloader_check.py.
# To pin a version: docker compose build --build-arg INSTALOADER_VERSION=4.16.1 backend
# If the install fails the build goes on and the tool shows up as "not installed" in the UI.
ARG INSTALOADER_VERSION=""
RUN ( uv venv --python 3.12 /opt/venvs/instaloader \
      && uv pip install --python /opt/venvs/instaloader/bin/python "instaloader${INSTALOADER_VERSION:+==${INSTALOADER_VERSION}}" ) \
 || { rm -rf /opt/venvs/instaloader; echo ">>> WARNING: Instaloader was not installed (see the error above)."; }

# Toutatis (Instagram contacts): Python library in its own environment, used by backend/wrappers/toutatis_check.py.
# To pin a version: docker compose build --build-arg TOUTATIS_VERSION=1.31 backend
# If the install fails the build goes on and the tool shows up as "not installed" in the UI.
ARG TOUTATIS_VERSION=""
RUN ( uv venv --python 3.12 /opt/venvs/toutatis \
      && uv pip install --python /opt/venvs/toutatis/bin/python "toutatis${TOUTATIS_VERSION:+==${TOUTATIS_VERSION}}" ) \
 || { rm -rf /opt/venvs/toutatis; echo ">>> WARNING: Toutatis was not installed (see the error above)."; }

# Blackbird: installed from source (clone + dependencies in a dedicated environment).
# To pin a version: docker compose build --build-arg BLACKBIRD_REF=<tag>
# If the install fails the build goes on and the tool shows up as "not installed" in the UI.
# Note: the repository does not contain the WhatsMyName site list (data/wmn-data.json); Blackbird
# downloads it on its first run. The wrapper in backend/wrappers/blackbird takes care of that.
ARG BLACKBIRD_REF=""
RUN mkdir -p /opt/blackbird \
 && ( git clone --depth 1 ${BLACKBIRD_REF:+--branch ${BLACKBIRD_REF}} https://github.com/p1ngul1n0/blackbird.git /opt/blackbird \
      && uv venv --python 3.12 /opt/blackbird/.venv \
      && uv pip install --python /opt/blackbird/.venv/bin/python -r /opt/blackbird/requirements.txt \
      && mkdir -p /opt/blackbird/data /opt/blackbird/logs /opt/blackbird/results \
      && rm -rf /opt/blackbird/.git ) \
 || echo ">>> WARNING: Blackbird was not installed (see the error above)."

# Photon (website crawler): installed from source (clone + dependencies in a dedicated environment).
# Two one-line fixes to Photon's code, applied with sed:
#  - a regular expression with "(?s)" in the middle, which Python 3.11+ rejects: without the fix
#    Photon silently skips the emails, the JavaScript files and the keys of every page;
#  - the HTML tags are replaced with a space instead of nothing, so an email at the end of a
#    paragraph is not glued to the next word (info@example.comContacts).
# To pin a version: docker compose build --build-arg PHOTON_REF=<tag or branch> backend
# If the install fails the build goes on and the tool shows up as "not installed" in the UI.
ARG PHOTON_REF=""
RUN mkdir -p /opt/photon \
 && ( git clone --depth 1 ${PHOTON_REF:+--branch ${PHOTON_REF}} https://github.com/s0md3v/Photon.git /opt/photon \
      && sed -i '/<(script)/{s/(?s)//;s/<(script)/(?s)<(script)/}' /opt/photon/photon.py \
      && sed -i "/<\[^<\]+?>/s/'', res)/' ', res)/" /opt/photon/photon.py \
      && uv venv --python 3.12 /opt/photon/.venv \
      && uv pip install --python /opt/photon/.venv/bin/python -r /opt/photon/requirements.txt \
      && rm -rf /opt/photon/.git ) \
 || { rm -rf /opt/photon/.venv; echo ">>> WARNING: Photon was not installed (see the error above)."; }

# SpiderFoot: installed from source (clone + dependencies in a dedicated environment). Only its modules about
# people (accounts, emails, usernames, names, phone numbers, leaks) are used: see backend/app/tools/spiderfoot.py.
# To pin a version: docker compose build --build-arg SPIDERFOOT_REF=<tag or branch> backend
# If the install fails the build goes on and the tool shows up as "not installed" in the UI.
ARG SPIDERFOOT_REF=""
RUN mkdir -p /opt/spiderfoot \
 && ( git clone --depth 1 ${SPIDERFOOT_REF:+--branch ${SPIDERFOOT_REF}} https://github.com/smicallef/spiderfoot.git /opt/spiderfoot \
      && uv venv --python 3.12 /opt/spiderfoot/.venv \
      && uv pip install --python /opt/spiderfoot/.venv/bin/python -r /opt/spiderfoot/requirements.txt \
      && rm -rf /opt/spiderfoot/.git ) \
 || { rm -rf /opt/spiderfoot/.venv; echo ">>> WARNING: SpiderFoot was not installed (see the error above)."; }

# PhoneInfoga: official release binary, picked by CPU architecture.
# (The project's install script asks questions on ARM machines such as Apple Silicon, so it cannot be used here.)
# To pin a version: docker compose build --build-arg PHONEINFOGA_VERSION=v2.11.0 backend
ARG PHONEINFOGA_VERSION=""
RUN set -eux; \
    case "$(uname -m)" in \
      x86_64|amd64)  PI_ARCH=x86_64 ;; \
      aarch64|arm64) PI_ARCH=arm64 ;; \
      *) echo "PhoneInfoga: unsupported architecture $(uname -m)"; exit 1 ;; \
    esac; \
    if [ -n "${PHONEINFOGA_VERSION}" ]; then \
      PI_URL="https://github.com/sundowndev/phoneinfoga/releases/download/${PHONEINFOGA_VERSION}/phoneinfoga_Linux_${PI_ARCH}.tar.gz"; \
    else \
      PI_URL="https://github.com/sundowndev/phoneinfoga/releases/latest/download/phoneinfoga_Linux_${PI_ARCH}.tar.gz"; \
    fi; \
    mkdir -p /opt/phoneinfoga; \
    curl -fsSL --retry 3 -o /tmp/phoneinfoga.tar.gz "$PI_URL"; \
    tar -xzf /tmp/phoneinfoga.tar.gz -C /opt/phoneinfoga; \
    rm -f /tmp/phoneinfoga.tar.gz; \
    chmod 755 /opt/phoneinfoga/phoneinfoga; \
    /opt/phoneinfoga/phoneinfoga version

# theHarvester: official source install with uv (needs Python 3.14).
# To pin a version: docker compose build --build-arg THEHARVESTER_REF=<tag>
# If the install fails the build goes on and the tool shows up as "not installed" in the UI.
ARG THEHARVESTER_REF=""
RUN mkdir -p /opt/theharvester \
 && ( git clone --depth 1 ${THEHARVESTER_REF:+--branch ${THEHARVESTER_REF}} https://github.com/laramies/theHarvester.git /opt/theharvester \
      && cd /opt/theharvester \
      && UV_PYTHON_DOWNLOADS=never uv sync --no-dev \
      && rm -rf .git ) \
 || echo ">>> WARNING: theHarvester was not installed (see the error above)."

# TruffleHog: official release binary (Go), installed with the project's script, which picks the
# right CPU (Intel/AMD or ARM) and checks the SHA-256 checksum of the download.
# To pin a version: docker compose build --build-arg TRUFFLEHOG_VERSION=v3.100.2 backend
# If the install fails the build goes on and the tool shows up as "not installed" in the UI.
ARG TRUFFLEHOG_VERSION=""
RUN mkdir -p /opt/trufflehog \
 && ( curl -fsSL --retry 3 -o /tmp/trufflehog-install.sh https://raw.githubusercontent.com/trufflesecurity/trufflehog/main/scripts/install.sh \
      && sh /tmp/trufflehog-install.sh -b /opt/trufflehog ${TRUFFLEHOG_VERSION} \
      && /opt/trufflehog/trufflehog --version ) \
 || echo ">>> WARNING: TruffleHog was not installed (see the error above)."; \
    rm -f /tmp/trufflehog-install.sh

# Gitleaks: official release binary (Go) for the right CPU (Intel/AMD or ARM), checked against the
# SHA-256 checksums published with the release. Without a version the latest release is used
# (8.30.1 if the latest cannot be found).
# To pin a version: docker compose build --build-arg GITLEAKS_VERSION=8.30.1 backend
# If the install fails the build goes on and the tool shows up as "not installed" in the UI.
ARG GITLEAKS_VERSION=""
RUN mkdir -p /opt/gitleaks \
 && ( case "$(uname -m)" in \
        x86_64|amd64)  GL_ARCH=x64 ;; \
        aarch64|arm64) GL_ARCH=arm64 ;; \
        armv7l)        GL_ARCH=armv7 ;; \
        *) echo "Gitleaks: unsupported architecture $(uname -m)"; false ;; \
      esac \
      && GL_VERSION="${GITLEAKS_VERSION#v}" \
      && if [ -z "$GL_VERSION" ]; then \
           GL_VERSION="$(curl -fsSLI -o /dev/null -w '%{url_effective}' https://github.com/gitleaks/gitleaks/releases/latest | sed -n 's#.*/tag/v\([0-9][0-9.]*\)$#\1#p')"; \
           [ -n "$GL_VERSION" ] || { GL_VERSION=8.30.1; echo "Gitleaks: latest release not found, using ${GL_VERSION}"; }; \
         fi \
      && echo "Gitleaks ${GL_VERSION} (${GL_ARCH})" \
      && GL_FILE="gitleaks_${GL_VERSION}_linux_${GL_ARCH}.tar.gz" \
      && GL_BASE="https://github.com/gitleaks/gitleaks/releases/download/v${GL_VERSION}" \
      && cd /tmp \
      && curl -fsSL --retry 3 -o "$GL_FILE" "$GL_BASE/$GL_FILE" \
      && curl -fsSL --retry 3 -o gitleaks-checksums.txt "$GL_BASE/gitleaks_${GL_VERSION}_checksums.txt" \
      && grep " ${GL_FILE}\$" gitleaks-checksums.txt | sha256sum -c - \
      && tar -xzf "$GL_FILE" -C /opt/gitleaks gitleaks \
      && chmod 755 /opt/gitleaks/gitleaks \
      && /opt/gitleaks/gitleaks version ) \
 || { rm -f /opt/gitleaks/gitleaks; echo ">>> WARNING: Gitleaks was not installed (see the error above)."; }; \
    rm -f /tmp/gitleaks_*.tar.gz /tmp/gitleaks-checksums.txt

# Informational check: every tool should at least start
RUN for t in maigret holehe; do \
      /opt/venvs/$t/bin/$t --help >/dev/null 2>&1 && echo "ok: $t" || echo ">>> WARNING: $t does not start"; \
    done; \
    /opt/venvs/ignorant/bin/python -c "import ignorant.modules, httpx, trio, anyio" >/dev/null 2>&1 && echo "ok: ignorant" || echo ">>> WARNING: ignorant does not start"; \
    /opt/venvs/instaloader/bin/python -c "import instaloader; print('ok: instaloader', instaloader.__version__)" 2>/dev/null || echo ">>> WARNING: instaloader does not start"; \
    /opt/venvs/toutatis/bin/python -c "from toutatis.core import getInfo, advanced_lookup" >/dev/null 2>&1 && echo "ok: toutatis" || echo ">>> WARNING: toutatis does not start"; \
    /opt/blackbird/.venv/bin/python /opt/blackbird/blackbird.py --help >/dev/null 2>&1 && echo "ok: blackbird" || echo ">>> WARNING: blackbird does not start"; \
    /opt/theharvester/.venv/bin/theHarvester -h >/dev/null 2>&1 && echo "ok: theHarvester" || echo ">>> WARNING: theHarvester does not start"; \
    /opt/photon/.venv/bin/python -W ignore /opt/photon/photon.py --help >/dev/null 2>&1 && echo "ok: photon" || echo ">>> WARNING: photon does not start"; \
    /opt/spiderfoot/.venv/bin/python -W ignore /opt/spiderfoot/sf.py --help >/dev/null 2>&1 && echo "ok: spiderfoot" || echo ">>> WARNING: spiderfoot does not start"; \
    if grep -qF '</\1>(?s)' /opt/photon/photon.py 2>/dev/null; then echo ">>> WARNING: Photon's regex fix was not applied: emails and keys will be missing"; fi

# ---------------------------------------------------------------------------
# Stage 2 - final image
# ---------------------------------------------------------------------------
FROM python:3.14-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DATA_DIR=/data \
    HOME=/home/app \
    PATH="/opt/bin:${PATH}"

# libimage-exiftool-perl: ExifTool for the "File" section; libcairo2: required by Maigret for its reports;
# git: TruffleHog and Gitleaks clone the repositories they scan; fonts-dejavu-core: Unicode fonts for the PDF reports.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libxml2 libxslt1.1 libcairo2 ca-certificates libimage-exiftool-perl git fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --create-home --uid 10001 app \
 && mkdir -p /data /opt/bin \
 && chown app:app /data

COPY --from=builder /opt/uv-python /opt/uv-python
COPY --from=builder /opt/venvs /opt/venvs
COPY --from=builder /opt/theharvester /opt/theharvester
COPY --from=builder /opt/phoneinfoga /opt/phoneinfoga
COPY --from=builder /opt/trufflehog /opt/trufflehog
COPY --from=builder /opt/gitleaks /opt/gitleaks
COPY --from=builder /opt/photon /opt/photon
COPY --from=builder /opt/spiderfoot /opt/spiderfoot
# Blackbird writes its data and results in its own folder: it must belong to the user running the service.
COPY --from=builder --chown=app:app /opt/blackbird /opt/blackbird
COPY wrappers /opt/wrappers
# Execute permission and Unix line endings, even if the project was extracted on Windows.
RUN sed -i 's/\r$//' /opt/wrappers/* && chmod 755 /opt/wrappers/*

# A tool appears in /opt/bin only if it was really installed: the UI then shows "not installed"
# instead of an error halfway through a scan.
RUN ln -s /opt/venvs/maigret/bin/maigret   /opt/bin/maigret \
 && ln -s /opt/venvs/holehe/bin/holehe     /opt/bin/holehe \
 && ln -s /opt/theharvester/.venv/bin/theHarvester /opt/bin/theHarvester \
 && { [ -x /opt/phoneinfoga/phoneinfoga ] && ln -s /opt/phoneinfoga/phoneinfoga /opt/bin/phoneinfoga || echo ">>> PhoneInfoga missing"; } \
 && { [ -x /opt/trufflehog/trufflehog ] && ln -s /opt/trufflehog/trufflehog /opt/bin/trufflehog || echo ">>> TruffleHog missing"; } \
 && { [ -x /opt/gitleaks/gitleaks ] && ln -s /opt/gitleaks/gitleaks /opt/bin/gitleaks || echo ">>> Gitleaks missing"; } \
 && { [ -f /opt/photon/photon.py ] && [ -x /opt/photon/.venv/bin/python ] && ln -s /opt/wrappers/photon /opt/bin/photon || echo ">>> Photon missing"; } \
 && { [ -f /opt/spiderfoot/sf.py ] && [ -x /opt/spiderfoot/.venv/bin/python ] && ln -s /opt/wrappers/spiderfoot /opt/bin/spiderfoot || echo ">>> SpiderFoot missing"; } \
 && { [ -f /opt/blackbird/blackbird.py ] && [ -x /opt/blackbird/.venv/bin/python ] && ln -s /opt/wrappers/blackbird /opt/bin/blackbird || echo ">>> Blackbird missing"; } \
 && { [ -x /opt/venvs/ignorant/bin/python ] && ln -s /opt/wrappers/ignorant-check /opt/bin/ignorant-check || echo ">>> Ignorant missing"; } \
 && { [ -x /opt/venvs/instaloader/bin/python ] && ln -s /opt/wrappers/instaloader-check /opt/bin/instaloader-check || echo ">>> Instaloader missing"; } \
 && { [ -x /opt/venvs/toutatis/bin/python ] && ln -s /opt/wrappers/toutatis-check /opt/bin/toutatis-check || echo ">>> Toutatis missing"; }

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY app ./app

USER app
EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=4s --start-period=10s --retries=6 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header"]

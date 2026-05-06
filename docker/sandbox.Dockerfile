FROM python:3.11-slim

RUN useradd --create-home --uid 1000 agent \
 && mkdir /workspace \
 && chown agent:agent /workspace

RUN pip install --no-cache-dir \
    numpy pandas matplotlib seaborn scipy scikit-learn \
    requests beautifulsoup4 lxml \
    pillow openpyxl python-dateutil pytz

# Read-only root FS + libs that lazily mkdir cache dirs = noisy warnings.
# Redirect HOME and the XDG dirs into /tmp (a writable tmpfs that's
# destroyed at task end). Belt-and-suspenders MPLCONFIGDIR for matplotlib
# specifically, since that's the lib we've already seen complain.
ENV HOME=/tmp \
    XDG_CACHE_HOME=/tmp/.cache \
    XDG_CONFIG_HOME=/tmp/.config \
    XDG_DATA_HOME=/tmp/.local/share \
    XDG_STATE_HOME=/tmp/.local/state \
    MPLCONFIGDIR=/tmp/.matplotlib

USER agent
WORKDIR /workspace
CMD ["sleep", "infinity"]

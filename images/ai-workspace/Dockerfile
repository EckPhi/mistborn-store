# syntax=docker/dockerfile:1
# AI Workspace: agents, toolchains and remote access in one unprivileged container.
# Claude Code and Rex are proprietary and are NOT in this image: the container downloads
# the pinned releases from their vendors on first start (see catalog.json).
FROM golang:1.27.5-trixie AS go
FROM rust:1.101.0-slim-trixie AS rust
FROM node:26.15.1-trixie-slim

SHELL ["/bin/bash", "-euo", "pipefail", "-c"]

RUN apt-get update \
  && apt-get upgrade -y \
  && apt-get install -y --no-install-recommends \
    age bash bubblewrap build-essential ca-certificates cmake curl fd-find file fzf gh git git-lfs gnupg \
    iproute2 jq less man-db neovim nftables openssh-client openssh-server pkg-config procps \
    python3 python3-dev python3-pip python3-seccomp python3-tomlkit python3-venv \
    ripgrep rsync socat sqlite3 supervisor tmux tree unzip wget xz-utils zip zsh zstd \
  && ln -s /usr/bin/fdfind /usr/local/bin/fd \
  && rm -rf /var/lib/apt/lists/* /etc/ssh/ssh_host_* /var/log/*.log /var/log/apt

COPY --from=go /usr/local/go /usr/local/go
COPY --from=rust /usr/local/rustup /usr/local/rustup
COPY --from=rust /usr/local/cargo/bin /usr/local/cargo/bin

# Herdr Core (Apache-2.0). Checksums as published in the release manifest.
ARG HERDR_CORE_VERSION=0.1.22
ARG HERDR_CORE_SHA256_AMD64=3054ec3992ce80c5715d721caa9dcefa6056721d15dc113f4750afce763ba5df
ARG HERDR_CORE_SHA256_ARM64=98757985245d45f8d73dd85e68b139b7f167c28488bb89edd9834c3f5a5cf4cf
RUN case "$(dpkg --print-architecture)" in \
    amd64) target=x86_64 sum=$HERDR_CORE_SHA256_AMD64 ;; \
    arm64) target=aarch64 sum=$HERDR_CORE_SHA256_ARM64 ;; \
  esac \
  && curl -fsSL --retry 5 -o /tmp/hc.tar.gz "https://releases.herdr.dev/core/$HERDR_CORE_VERSION/herdr-core-linux-$target.tar.gz" \
  && echo "$sum  /tmp/hc.tar.gz" | sha256sum -c - \
  && mkdir /tmp/hc && tar -xzf /tmp/hc.tar.gz -C /tmp/hc \
  && install -m 755 "$(find /tmp/hc -name herdr-core -type f)" /usr/local/bin/herdr-core \
  && ln -s herdr-core /usr/local/bin/hc \
  && rm -rf /tmp/hc /tmp/hc.tar.gz

# Agents and tools, from committed lockfiles with an integrity hash for every package.
# Install scripts never run; the launchers in catalog.json point at the real binaries.
COPY tools /opt/ai-workspace/tools
COPY agents /opt/ai-workspace/agents
COPY catalog.json /opt/ai-workspace/catalog.json
RUN cd /opt/ai-workspace/tools \
  && pip install --no-cache-dir --break-system-packages --require-hashes -r requirements.txt \
  && npm ci --ignore-scripts --no-audit --no-fund \
  && ln -s /opt/ai-workspace/tools/node_modules/@jdxcode/mise-linux-*/bin/mise /usr/local/bin/mise \
  && cd ../agents \
  && for agent in $(jq -r '.agents | to_entries[] | select(.value.bundled and .value.npm) | .key' ../catalog.json); do \
    (cd "$agent" && npm ci --ignore-scripts --no-audit --no-fund \
      && rm -rf node_modules/*-musl node_modules/@*/*-musl node_modules/*-baseline); \
  done \
  && uv venv --python /usr/bin/python3 vibe/venv \
  && uv pip install --no-cache --python vibe/venv/bin/python --require-hashes -r vibe/requirements.txt \
  && npm cache clean --force && rm -rf /root/.npm /root/.cache

COPY rootfs/ /

# The root filesystem is read-only at run time, so files that depend on settings are links into /run.
RUN userdel -r node && groupadd -g 1000 dev && useradd -m -u 1000 -g 1000 -s /bin/bash -p '*' dev \
  && mkdir -p /home/dev/projects /var/lib/ai-workspace /backups /etc/claude-code /run/sshd \
  && chown dev:dev /home/dev/projects /backups && chmod 700 /home/dev \
  && ln -s /run/ai-workspace/etc/claude-managed-settings.json /etc/claude-code/managed-settings.json \
  && mkdir -p /etc/codex && ln -s /run/ai-workspace/etc/codex.toml /etc/codex/config.toml \
  && rm -f /etc/machine-id && ln -s /run/ai-workspace/machine-id /etc/machine-id \
  && chmod 755 /usr/local/bin/ai-workspace \
  && python3 -m compileall -q /usr/local/lib/ai-workspace

ENV RUSTUP_HOME=/usr/local/rustup LANG=C.UTF-8
EXPOSE 2222 3006
VOLUME ["/home/dev", "/home/dev/projects", "/var/lib/ai-workspace"]
HEALTHCHECK --interval=30s --timeout=10s --start-period=5m --retries=3 \
  CMD ["setpriv", "--reuid=dev", "--regid=dev", "--init-groups", "ai-workspace", "health"]
ENTRYPOINT ["python3", "-I", "/usr/local/lib/ai-workspace/init.py"]

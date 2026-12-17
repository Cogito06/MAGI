# MAGI：飞书反馈机器人 + 三台 Codex 修复流水线，一个镜像全装好。
# 自带 Node 22、Python 3、git、GitHub CLI、Codex CLI、Playwright + Chromium。
# 你们的项目还要别的工具链（Go、Rust、某个数据库……），以这个镜像为底再装：FROM magi，然后 RUN apt-get install ...
FROM node:22-bookworm

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_BREAK_SYSTEM_PACKAGES=1 \
    COREPACK_ENABLE_DOWNLOAD_PROMPT=0 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    MAGI_DATA=/data \
    MAGI_CONFIG=/config/secrets.env \
    CODEX_HOME=/data/codex \
    CODEX_SANDBOX=danger-full-access

# Python、git、GitHub CLI
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 python3-pip python3-venv git ca-certificates curl gnupg tini \
 && curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg -o /usr/share/keyrings/githubcli-archive-keyring.gpg \
 && echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" \
      > /etc/apt/sources.list.d/github-cli.list \
 && apt-get update && apt-get install -y --no-install-recommends gh \
 && rm -rf /var/lib/apt/lists/* \
 # git 推分支时用 gh 给的凭据（gh 读配置里的 GH_TOKEN）
 && git config --system credential.https://github.com.helper '!gh auth git-credential' \
 && git config --system --add safe.directory '*'

# Codex CLI
RUN npm install -g @openai/codex && npm cache clean --force

WORKDIR /app
COPY requirements.txt package.json ./
RUN pip3 install --no-cache-dir -r requirements.txt \
 && npm install --omit=dev --no-audit --no-fund --ignore-scripts \
 && npx playwright install --with-deps chromium \
 && rm -rf /var/lib/apt/lists/* && npm cache clean --force

COPY . .

VOLUME ["/data", "/config"]
ENTRYPOINT ["tini", "--", "python3", "/app/cli.py"]
CMD ["run"]

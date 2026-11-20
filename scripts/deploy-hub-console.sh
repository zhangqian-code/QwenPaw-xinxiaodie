#!/bin/bash
# Deploy the Hub web console (console/dist) to the production server.
#
#   scripts/deploy-hub-console.sh                # build + brand + deploy
#   scripts/deploy-hub-console.sh --reuse-dist   # upload existing dist only
#
# Fast path when the desktop app was just packaged: its build already
# produced a brand-applied, precompressed console/dist — pass --reuse-dist
# to upload that instead of building again.
#
# Defaults can be overridden via environment variables:
#   HUB_SSH_HOST, HUB_SSH_PORT, HUB_CONSOLE_DIR, HUB_SERVICE,
#   HUB_KEEP_BACKUPS (default 3), HUB_PUBLIC_URL (default https://hub.xzkingdee.com)
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DIST="$REPO_ROOT/console/dist"

HUB_SSH_HOST="${HUB_SSH_HOST:-root@222.187.27.170}"
HUB_SSH_PORT="${HUB_SSH_PORT:-2522}"
HUB_CONSOLE_DIR="${HUB_CONSOLE_DIR:-}"
HUB_SERVICE="${HUB_SERVICE:-qwenpaw-hub}"
HUB_KEEP_BACKUPS="${HUB_KEEP_BACKUPS:-3}"
HUB_PUBLIC_URL="${HUB_PUBLIC_URL:-https://hub.xzkingdee.com}"
SSH_OPTS=(-p "$HUB_SSH_PORT" -o BatchMode=yes -o ConnectTimeout=10)
SCP_OPTS=(-P "$HUB_SSH_PORT" -o BatchMode=yes -o ConnectTimeout=10)

REUSE_DIST=0
for arg in "$@"; do
  case "$arg" in
    --reuse-dist) REUSE_DIST=1 ;;
    *) echo "unknown argument: $arg (supported: --reuse-dist)" >&2; exit 1 ;;
  esac
done

log() { printf '\033[1;34m[deploy]\033[0m %s\n' "$*"; }
die() { printf '\033[1;31m[deploy] ERROR:\033[0m %s\n' "$*" >&2; exit 1; }

# --- 1. build (unless reusing the desktop packaging output) -----------------
if [ "$REUSE_DIST" = "0" ]; then
  log "building console (production)…"
  ( cd "$REPO_ROOT/console" && \
    node --max-old-space-size=8192 node_modules/vite/bin/vite.js build --mode production )
  log "applying brand overlay…"
  bash "$REPO_ROOT/scripts/pack-tauri/apply_brand.sh" "$DIST"
  log "precompressing (MUST run after apply_brand)…"
  ( cd "$REPO_ROOT/console" && node scripts/precompress-assets.mjs )
else
  log "reusing existing console/dist (desktop packaging output)"
fi

# --- 2. sanity checks on the artifact ---------------------------------------
[ -f "$DIST/index.html" ] || die "console/dist/index.html missing — build first"
grep -q "新小蝶" "$DIST/index.html" || die "dist not brand-applied (index.html lacks 新小蝶)"
LOCAL_HASH=$(shasum -a 256 "$DIST/index.html" | awk '{print $1}')
log "artifact ok · index.html sha256 $LOCAL_HASH"

# Resolve the directory selected by the running service's release configuration.
if [ -z "$HUB_CONSOLE_DIR" ]; then
  HUB_CONSOLE_DIR=$(ssh "${SSH_OPTS[@]}" "$HUB_SSH_HOST" bash -s -- "$HUB_SERVICE" <<'RESOLVE_CONSOLE'
set -euo pipefail
python3 - "$1" <<'PY'
import shlex
import subprocess
import sys

environment = subprocess.check_output(
    ["systemctl", "show", sys.argv[1], "--property=Environment", "--value"],
    text=True,
)
settings = dict(item.split("=", 1) for item in shlex.split(environment) if "=" in item)
print(settings.get(
    "QWENPAW_CONSOLE_STATIC_DIR",
    "/root/.qwenpaw/venv/lib/python3.12/site-packages/qwenpaw/console",
))
PY
RESOLVE_CONSOLE
  )
fi
[ -n "$HUB_CONSOLE_DIR" ] || die "could not resolve the server console directory"
log "server console directory: $HUB_CONSOLE_DIR"

# --- 3. package & upload ------------------------------------------------------
TARBALL=$(mktemp -t hub-console).tar.gz
trap 'rm -f "$TARBALL"' EXIT
# COPYFILE_DISABLE keeps macOS AppleDouble (._*) metadata out of the archive.
( cd "$DIST" && COPYFILE_DISABLE=1 tar --no-xattrs -czf "$TARBALL" . )
log "tarball $(du -h "$TARBALL" | cut -f1), uploading to ${HUB_SSH_HOST}…"
scp "${SCP_OPTS[@]}" "$TARBALL" "$HUB_SSH_HOST:/tmp/qwenpaw-console-deploy.tar.gz"

# --- 4. remote swap with backup + readiness wait ------------------------------
log "swapping on server (backup + stop + start + wait)…"
ssh "${SSH_OPTS[@]}" "$HUB_SSH_HOST" bash -s -- "$HUB_CONSOLE_DIR" "$HUB_SERVICE" "$HUB_KEEP_BACKUPS" <<'REMOTE'
set -euo pipefail
CONSOLE_DIR="$1"; SERVICE="$2"; KEEP="$3"
BASE="$(dirname "$CONSOLE_DIR")"
TS=$(date +%Y%m%d-%H%M%S)
CAND="$BASE/console.candidate-$TS"
mkdir -p "$CAND"
tar -xzf /tmp/qwenpaw-console-deploy.tar.gz -C "$CAND"
find "$CAND" -name "._*" -type f -delete
echo "candidate files: $(find "$CAND" -type f | wc -l)"
systemctl stop "$SERVICE"
mv "$CONSOLE_DIR" "$CONSOLE_DIR.backup-$TS"
mv "$CAND" "$CONSOLE_DIR"
rm -f /tmp/qwenpaw-console-deploy.tar.gz
systemctl start "$SERVICE"
echo "backup: $(basename "$CONSOLE_DIR").backup-$TS"
# Wait up to 45s — checking within the restart second misjudges (round-1 lesson).
OK=0
for i in $(seq 1 15); do
  sleep 3
  CODE=$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8088/ || true)
  if [ "$CODE" = "200" ]; then OK=1; echo "ready after ~$((i*3))s"; break; fi
done
[ "$OK" = "1" ] || { echo "SERVICE NOT READY after 45s — restoring backup"; \
  systemctl stop "$SERVICE"; \
  mv "$CONSOLE_DIR" "$CAND"; mv "$CONSOLE_DIR.backup-$TS" "$CONSOLE_DIR"; \
  systemctl start "$SERVICE"; exit 1; }
sha256sum "$CONSOLE_DIR/index.html" | awk '{print "server index.html sha256", $1}'
# Keep only the newest N backups.
ls -1d "$CONSOLE_DIR".backup-* 2>/dev/null | sort | head -n -"$KEEP" | xargs rm -rf || true
REMOTE

# --- 5. public verification ---------------------------------------------------
log "verifying public endpoints…"
for path in /login /hub/admin; do
  CODE=$(curl -s -o /dev/null -w "%{http_code}" "$HUB_PUBLIC_URL$path")
  [ "$CODE" = "200" ] || die "public $path returned $CODE"
  log "$path → 200"
done
curl -s "$HUB_PUBLIC_URL/login" -o /tmp/hub-deploy-check.html
grep -q "新小蝶" /tmp/hub-deploy-check.html || die "public login page lacks 新小蝶"
PUBLIC_HASH=$(shasum -a 256 /tmp/hub-deploy-check.html | awk '{print $1}')
[ "$PUBLIC_HASH" = "$LOCAL_HASH" ] || die "public index.html hash mismatch (cache or CDN?)"
log "public index.html sha256 matches local artifact ✓"
log "done — $HUB_PUBLIC_URL is serving this build."

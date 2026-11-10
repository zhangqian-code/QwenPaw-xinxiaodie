#!/bin/bash
# One-command macOS packaging for 新小蝶.
#
#   scripts/pack-tauri/pack-macos.sh                       # full variant
#   scripts/pack-tauri/pack-macos.sh --variant slim        # smaller installer
#   scripts/pack-tauri/pack-macos.sh --variant minimal --install
#
# Variants (forwarded as QWENPAW_PACK_EXTRAS):
#   full     every optional integration (default; ~3.6 GB app / ~1.2 GB zip)
#   slim     channels,hub,local    (drops whisper/torch, codex CLI, qoder, data)
#   minimal  local                 (plain chat client)
#
# The wrapper only prepares the environment, runs the upstream build script,
# checks the exit code, verifies the artifact and optionally installs it.
# All real work stays in scripts/pack-tauri/build_macos_pyinstaller.sh.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
VARIANT="full"
INSTALL=0
SKIP_BACKEND=0

usage() {
    sed -n '2,16p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
    exit "${1:-0}"
}

while [ $# -gt 0 ]; do
    case "$1" in
        --variant) VARIANT="${2:?--variant needs a value}"; shift 2 ;;
        --variant=*) VARIANT="${1#*=}"; shift ;;
        --install) INSTALL=1; shift ;;
        --skip-backend) SKIP_BACKEND=1; shift ;;
        -h|--help) usage 0 ;;
        *) echo "unknown argument: $1" >&2; usage 1 ;;
    esac
done

case "$VARIANT" in
    full) EXTRAS="full" ;;
    slim) EXTRAS="channels,hub,local" ;;
    minimal) EXTRAS="local" ;;
    *) echo "ERROR: --variant must be full|slim|minimal (got: $VARIANT)" >&2; exit 1 ;;
esac

# --- environment ------------------------------------------------------------
# Prepended so the packaging script picks the pinned uv/rustc, not whatever is
# on the login PATH (system uv is too old for this build).
[ -d "$REPO_ROOT/.venv-byoc/bin" ] && PATH="$REPO_ROOT/.venv-byoc/bin:$PATH"
[ -d "$HOME/.cargo/bin" ] && PATH="$HOME/.cargo/bin:$PATH"
export PATH

# Only route through the local proxy when it is actually listening; otherwise
# leave the caller's proxy settings untouched (other machines may not have one).
if nc -z 127.0.0.1 7890 2>/dev/null; then
    export HTTP_PROXY="${HTTP_PROXY:-http://127.0.0.1:7890}"
    export HTTPS_PROXY="${HTTPS_PROXY:-http://127.0.0.1:7890}"
    export NO_PROXY="${NO_PROXY:-localhost,127.0.0.1,mirrors.aliyun.com}"
fi

export UV_DEFAULT_INDEX="${UV_DEFAULT_INDEX:-https://mirrors.aliyun.com/pypi/simple/}"
export PIP_INDEX_URL="${PIP_INDEX_URL:-https://mirrors.aliyun.com/pypi/simple/}"
export QWENPAW_PACK_EXTRAS="$EXTRAS"

# Reuse console/node_modules when present: `npm ci` costs minutes and the
# dependency set only changes with package-lock.json. Set FORCE_NPM_CI=1 to
# force a clean install.
if [ -d "$REPO_ROOT/console/node_modules" ] && [ -z "${FORCE_NPM_CI:-}" ]; then
    export SKIP_NPM_CI=1
fi

# Pre-downloaded wheels for packages whose sdist shells fetch binaries from
# GitHub at build time (dbt-core-experimental-parser).
PREBUILT="$REPO_ROOT/.venv-byoc/prebuilt-wheels"
if [ -d "$PREBUILT" ]; then
    export PIP_FIND_LINKS="${PIP_FIND_LINKS:-$PREBUILT}"
fi

LOG="/private/tmp/package-macos-$(date +%Y%m%d-%H%M%S).log"
echo "variant : $VARIANT (extras: $EXTRAS)"
echo "log     : $LOG"
echo ""

if [ "$SKIP_BACKEND" = "1" ]; then
    echo "backend : reused (--skip-backend; Python sources must be unchanged)"
    export SKIP_BACKEND=1
fi

set +e
bash "$REPO_ROOT/scripts/pack-tauri/build_macos_pyinstaller.sh" > "$LOG" 2>&1
STATUS=$?
set -e

if [ "$STATUS" -ne 0 ]; then
    echo "BUILD FAILED (exit $STATUS). Last lines:" >&2
    tail -25 "$LOG" >&2
    echo "" >&2
    echo "Full log: $LOG" >&2
    exit "$STATUS"
fi

# --- verify ----------------------------------------------------------------
APP="$REPO_ROOT/dist/tauri-macos/新小蝶.app"
ZIP=$(ls -1 "$REPO_ROOT"/dist/Xinxiaodie-Tauri-*-macOS.zip 2>/dev/null | tail -1 || true)
[ -d "$APP" ] || { echo "ERROR: app bundle missing: $APP" >&2; exit 1; }

VERSION=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleShortVersionString' "$APP/Contents/Info.plist")
ICON_APP=$(md5 -q "$APP/Contents/Resources/icon.icns" 2>/dev/null || echo missing)
ICON_SRC=$(md5 -q "$REPO_ROOT/console/src-tauri/icons/icon.icns" 2>/dev/null || echo source-missing)
codesign -v "$APP" 2>/dev/null || { echo "ERROR: signature verification failed" >&2; exit 1; }

echo ""
echo "== artifact =="
echo "app     : $APP"
[ -n "$ZIP" ] && echo "zip     : $ZIP ($(du -h "$ZIP" | cut -f1))"
echo "version : $VERSION"
echo "size    : $(du -sh "$APP" | cut -f1)"
if [ "$ICON_APP" = "$ICON_SRC" ]; then
    echo "icon    : OK (app matches console/src-tauri/icons/icon.icns)"
else
    echo "icon    : MISMATCH — app=$ICON_APP source=$ICON_SRC" >&2
    echo "          tauri.conf.json bundle.icon must point at icons/icon.icns" >&2
    exit 1
fi

if [ "$INSTALL" = "1" ]; then
    echo ""
    echo "== installing to /Applications =="
    pkill -f '新小蝶.app/Contents/MacOS/qwenpaw-desktop' 2>/dev/null || true
    pkill -f '新小蝶.app.*qwenpaw-backend' 2>/dev/null || true
    sleep 2
    rm -rf /Applications/新小蝶.app
    ditto "$APP" /Applications/新小蝶.app
    codesign -v /Applications/新小蝶.app
    open /Applications/新小蝶.app
    echo "installed and launched"
fi

echo ""
echo "OK — build log: $LOG"

#!/usr/bin/env bash
# Build QwenPaw with Tauri for macOS (PyInstaller backend)
# Creates a self-contained desktop app with bundled Python backend
#
# Usage:
#   ./scripts/pack-tauri/build_macos_pyinstaller.sh

set -e

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO_ROOT"

VERSION=$(sed -n 's/^__version__[[:space:]]*=[[:space:]]*"\([^"]*\)".*/\1/p' src/qwenpaw/__version__.py)

echo "========================================="
echo "QwenPaw Tauri Build - macOS (PyInstaller)"
echo "========================================="
echo "Version: ${VERSION}"
echo ""

SIGN_MACOS_BUNDLE="${REPO_ROOT}/scripts/pack-tauri/sign_macos_bundle.sh"

# Step 0: Prerequisites
echo "== Step 0: Checking Prerequisites =="
missing=()

if command -v npm &>/dev/null; then
    echo "  [OK] npm ($(npm --version))"
else
    echo "  [MISSING] npm"
    echo "    Install Node.js: https://nodejs.org/"
    missing+=("npm")
fi

if command -v rustc &>/dev/null; then
    echo "  [OK] rustc ($(rustc --version))"
else
    echo "  [MISSING] rustc (Rust)"
    echo "    Install: https://rustup.rs"
    missing+=("rustc")
fi

if command -v uv &>/dev/null; then
    echo "  [OK] uv ($(uv --version))"
else
    echo "  [MISSING] uv"
    echo "    Install: https://docs.astral.sh/uv/getting-started/installation/"
    missing+=("uv")
fi

if [ ${#missing[@]} -gt 0 ]; then
    echo ""
    echo "Missing prerequisites: ${missing[*]}"
    echo "Install the missing tools and re-run this script."
    exit 1
fi
echo ""

if [ ! -f "${SIGN_MACOS_BUNDLE}" ]; then
    echo "ERROR: macOS signing helper not found at ${SIGN_MACOS_BUNDLE}"
    exit 1
fi

if [ -z "${APPLE_SIGNING_IDENTITY:-}" ] && [ -z "${APPLE_CERTIFICATE:-}" ]; then
    # The Tauri app and PyInstaller sidecar are native Mach-O executables.
    # Keep their signature state consistent with ad-hoc signatures when no
    # Developer ID certificate is configured. This matches the legacy desktop
    # package behavior: signed enough for local loading, not notarized.
    export APPLE_SIGNING_IDENTITY="-"
    echo "Using ad-hoc macOS code signing"
fi
if [ -z "${PYINSTALLER_CODESIGN_IDENTITY:-}" ]; then
    # PyInstaller uses the same identity as the final app for bundled Mach-O
    # files; "-" means ad-hoc signing on macOS.
    export PYINSTALLER_CODESIGN_IDENTITY="${APPLE_SIGNING_IDENTITY:-}"
fi
echo ""

# Step 1: Build console static assets
echo "== Step 1: Building Console Static Assets =="
cd console
if [ -n "${SKIP_NPM_CI:-}" ]; then
    # Local builds behind bulk-deletion guards can reuse node_modules;
    # run "npm install" manually before setting this.
    echo "Skipping npm ci (SKIP_NPM_CI set); reusing node_modules"
else
    npm ci
fi
echo "Generating Tauri icons..."
npm exec -- tauri icon ../scripts/pack/assets/brand-xinxiaodie.png
echo "Syncing Tauri version..."
node ../scripts/pack-tauri/sync_tauri_version.mjs
echo "Building console frontend..."
npm run build:prod
# Brand strings are applied to the build OUTPUT only — the source tree stays
# upstream-pristine (locale/HTML rebrand edits live in apply_brand.sh, not in
# src/locales). See apply_brand.sh for the replacement rules.
echo "Applying 新小蝶 brand to build output..."
bash ../scripts/pack-tauri/apply_brand.sh dist
# build:prod's precompress ran BEFORE the brand replacement, so the .gz/.br
# sidecars embed pre-brand strings. Tauri serves them preferentially —
# regenerate from the brand-applied raw files or the bundle ships stale text.
find dist \( -name '*.gz' -o -name '*.br' \) -type f -delete
echo "Recompressing brand-applied assets..."
node scripts/precompress-assets.mjs
cd ..
echo "Console static assets built"
echo ""

# Step 2: Build PyInstaller backend
echo "== Step 2: Building PyInstaller Backend =="
if [ -n "${SKIP_BACKEND:-}" ]; then
    # Reuse is only safe when Python sources and packaging deps are unchanged;
    # the bundler still needs binaries/qwenpaw-backend to embed.
    if [ ! -e "console/src-tauri/binaries/qwenpaw-backend" ]; then
        echo "ERROR: SKIP_BACKEND is set but console/src-tauri/binaries/qwenpaw-backend is missing" >&2
        exit 1
    fi
    echo "Skipping PyInstaller build (SKIP_BACKEND set); reusing existing backend"
else
    bash scripts/pack-tauri/build_pyinstaller.sh
    echo "PyInstaller backend built"
fi
echo ""

echo "== Step 2b: Signing PyInstaller Backend =="
bash "${SIGN_MACOS_BUNDLE}" \
    "${REPO_ROOT}/console/src-tauri/binaries/qwenpaw-backend" \
    "${APPLE_SIGNING_IDENTITY}"
echo "PyInstaller backend signed"
echo ""

# Tauri's macOS bundler strips extended attributes with `xattr -r`. Some
# environments put a different `xattr` first on PATH — anaconda ships a Python
# reimplementation that rejects -r (exit 64) — which fails bundling with the
# opaque "failed to run xattr". Prefer the system implementation.
if [ -x /usr/bin/xattr ]; then
    RESOLVED_XATTR="$(command -v xattr 2>/dev/null || true)"
    if [ "$RESOLVED_XATTR" != "/usr/bin/xattr" ]; then
        XATTR_SHIM="$(mktemp -d)"
        ln -sf /usr/bin/xattr "$XATTR_SHIM/xattr"
        PATH="$XATTR_SHIM:$PATH"
        export PATH
        trap 'rm -rf "$XATTR_SHIM"' EXIT
        echo "Using system xattr (PATH had: ${RESOLVED_XATTR:-none})"
    fi
fi

# Step 3: Build Tauri app
echo "== Step 3: Building Tauri App =="
BUNDLE_DIR="${REPO_ROOT}/console/src-tauri/target/release/bundle"

build_tauri_app() {
    rm -rf "${BUNDLE_DIR}/dmg" "${BUNDLE_DIR}/macos"
    # Tauri CLI >= 2.11 maps the environment's CI variable onto its own
    # strict boolean --ci flag, so an ambient CI=1 (common on developer
    # machines and CI runners alike) makes it exit with
    # "invalid value '1' for '--ci'" before any bundling starts. Setting the
    # variable explicitly to "true" keeps the documented boolean contract and
    # forces non-interactive mode, which is what a packaging script wants;
    # unsetting it is not enough, because an empty value fails validation too.
    ( cd console && CI=true npm exec -- tauri build \
        --config src-tauri/tauri.version.conf.json \
        --bundles app )
}

echo "Building for macOS..."
if ! build_tauri_app; then
    # The bundler intermittently dies with "failed to run xattr" while clearing
    # extended attributes; it succeeds on a clean retry. Anything else must
    # still fail the build, so the retry is attempted exactly once.
    echo "Tauri bundling failed; retrying once after clearing the bundle directory"
    build_tauri_app || { echo "ERROR: Tauri build failed twice" >&2; exit 1; }
fi
echo "Tauri app built"
echo ""

# The bundle is named after the configured productName (新小蝶), so locate
# it dynamically instead of hardcoding a product name.
APP_PATH="$(find "${BUNDLE_DIR}/macos" -maxdepth 1 -name '*.app' -print -quit)"
if [ -z "${APP_PATH}" ] || [ ! -d "${APP_PATH}" ]; then
    echo "ERROR: No Tauri macOS app found under ${BUNDLE_DIR}/macos"
    exit 1
fi
echo "Built app bundle: ${APP_PATH}"
HELPER_PATH="${APP_PATH}/Contents/MacOS/qwenpaw-computer-use-helper"
if [ ! -x "${HELPER_PATH}" ]; then
    echo "ERROR: Computer Use helper was not bundled at ${HELPER_PATH}"
    exit 1
fi

echo "== Step 3b: Signing Final macOS App =="
bash "${SIGN_MACOS_BUNDLE}" \
    "${APP_PATH}" \
    "${APPLE_SIGNING_IDENTITY}"
echo "Final macOS app signed and verified"
echo ""

# Step 4: Collect distribution artifacts
echo "== Step 4: Collecting Distribution Artifacts =="
DIST="${DIST:-dist}"
if [[ "${DIST}" = /* ]]; then
    DIST_ROOT="${DIST}"
else
    DIST_ROOT="${REPO_ROOT}/${DIST}"
fi
DIST_DIR="${DIST_ROOT}/tauri-macos"
rm -rf "${DIST_DIR}"
mkdir -p "${DIST_DIR}"

# Match the legacy macOS package shape: one zip containing one .app bundle.
cp -R "${APP_PATH}" "${DIST_DIR}/"
STAGED_APP_PATH="${DIST_DIR}/$(basename "${APP_PATH}")"
echo ".app copied to ${STAGED_APP_PATH}"

# Create ZIP archive
ZIP_NAME="${DIST_ROOT}/Xinxiaodie-Tauri-${VERSION}-macOS.zip"
if [ -f "${ZIP_NAME}" ]; then
    rm -f "${ZIP_NAME}"
fi
if command -v ditto &>/dev/null; then
    ditto -c -k --sequesterRsrc --keepParent "${STAGED_APP_PATH}" "${ZIP_NAME}"
else
    cd "${DIST_DIR}"
    zip -r "${ZIP_NAME}" "$(basename "${STAGED_APP_PATH}")"
    cd "${REPO_ROOT}"
fi

if [ -f "${ZIP_NAME}" ]; then
    SIZE=$(du -sh "${ZIP_NAME}" | cut -f1)
    echo "Created ${ZIP_NAME} (${SIZE})"
else
    echo "ERROR: Failed to create ZIP archive"
    exit 1
fi
echo ""

UPDATER_NAME="${DIST_ROOT}/Xinxiaodie-Tauri-${VERSION}-macOS.app.tar.gz"
if [ -n "${TAURI_SIGNING_PRIVATE_KEY:-}" ]; then
    case "$(uname -m)" in
        arm64 | aarch64) UPDATER_TARGET="darwin-aarch64" ;;
        *) UPDATER_TARGET="darwin-x86_64" ;;
    esac
    python \
        "${REPO_ROOT}/scripts/pack-tauri/generate_update_manifest.py" \
        stage \
        --bundle-dir "${BUNDLE_DIR}/macos" \
        --pattern '*.app.tar.gz' \
        --target "${UPDATER_TARGET}" \
        --output "${UPDATER_NAME}" \
        --pubkey-config \
        "${REPO_ROOT}/console/src-tauri/tauri.version.conf.json"
    UPDATER_RESULT="${UPDATER_NAME}"
else
    UPDATER_RESULT="not generated (updater signing key is not set)"
    echo "Skipping Tauri updater artifact staging: ${UPDATER_RESULT}"
fi

echo ""
echo "========================================="
echo "Build Complete!"
echo "========================================="
echo "App:          ${APP_PATH}"
echo "Distribution: ${DIST_DIR}"
echo "Archive:      ${ZIP_NAME}"
echo "Updater:      ${UPDATER_RESULT}"
echo ""
echo "Test: open \"${STAGED_APP_PATH}\""
echo ""

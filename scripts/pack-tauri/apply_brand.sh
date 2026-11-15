#!/bin/bash
# Apply the 新小蝶 brand to built console assets (dist/).
#
# The source tree stays upstream-pristine: locale/HTML brand edits happen ONLY
# in the build output, so upstream updates merge without conflicts. Rerunning
# a build reruns this script; nothing to hand-merge.
#
# Implementation notes (learned the hard way — do not "simplify" back):
#   * Operates at BYTE level. `perl -CSD` (character decoding) double-encodes
#     the replacement literal and corrupts every rewritten string; byte-level
#     matching is immune to input encoding mixtures (vite emits raw UTF-8).
#   * UTF-8 Han = [\xE4-\xE9][\x80-\xBF]{2}; 新小蝶 =
#     \xE6\x96\xB0 \xE5\xB0\x8F \xE8\x9D\xB6.
#   * Rules (order matters): drop Latin-brand spacing next to Han characters
#     ("更新 QwenPaw？" -> "更新新小蝶？"), then plain replacement (English copy
#     keeps its spaces: "the QwenPaw backend").
#   * Case-sensitivity is deliberate: lowercase "qwenpaw" is the integration
#     surface (~/.qwenpaw paths, qwenpaw[codex] extras, `qwenpaw app`) and
#     must survive verbatim. CamelCase integration surfaces must survive too:
#       - `window.QwenPaw` / `globalThis.QwenPaw` are the plugin API globals;
#       - URLs containing `QwenPaw` point to upstream documentation/source.
#     Renaming either silently breaks plugins or produces dead links. They are
#     protected via placeholders and restored after display-copy replacement.
#
# Usage: apply_brand.sh <dist-dir>
set -euo pipefail

DIST="${1:?usage: apply_brand.sh <dist-dir>}"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
[ -d "$DIST" ] || { echo "ERROR: dist dir not found: $DIST" >&2; exit 1; }

HAN='[\xE4-\xE9][\x80-\xBF]{2}'
BRAND='\xE6\x96\xB0\xE5\xB0\x8F\xE8\x9D\xB6'

COUNT=0
# Placeholders must not contain "QwenPaw" or the display-copy replacement
# would rewrite them. -0777 slurps the whole file so protection and restore
# happen in one pass, including minified JavaScript.
API_PLACEHOLDER='__XINXIAODIE_API_GLOBAL__'
URL_PLACEHOLDER='__XINXIAODIE_UPSTREAM_URL_BRAND__'
while IFS= read -r -d '' f; do
    perl -0777 -pi -e "s{(https?:[\\\\/]{2}[^\"'<>[:space:]]*)QwenPaw}{\$1$URL_PLACEHOLDER}g; s{\\b((?:window|globalThis)\\.)QwenPaw}{\$1$API_PLACEHOLDER}g; s/($HAN) QwenPaw/\$1$BRAND/g; s/QwenPaw ($HAN)/$BRAND\$1/g; s/QwenPaw/$BRAND/g; s/$API_PLACEHOLDER/QwenPaw/g; s/$URL_PLACEHOLDER/QwenPaw/g" "$f"
    COUNT=$((COUNT + 1))
done < <(find "$DIST" -type f \( -name '*.js' -o -name '*.html' -o -name '*.json' \) ! -name '*.map' -print0)

# Brand assets over the upstream public files — build output only.
# Header wordmark (AppBrand.tsx, light/dark), square icon (menu bar, loading
# page, default avatar), favicon. Upstream sources in public/ stay untouched.
# Parallel arrays, not `declare -A`: macOS ships bash 3.2, where associative
# arrays do not exist and silently break the copy loop.
ASSETS="$REPO_ROOT/scripts/pack/assets"
BRAND_TARGETS=(online.svg logo-light.svg logo-dark.svg qwenpaw.png qwenpaw-avatar.gif)
BRAND_SOURCES=(
    brand-xinxiaodie-favicon.svg
    brand-xinxiaodie-logo-light.svg
    brand-xinxiaodie-logo-dark.svg
    brand-xinxiaodie.png
    brand-xinxiaodie-avatar.gif
)
index=0
while [ "$index" -lt "${#BRAND_TARGETS[@]}" ]; do
    target="${BRAND_TARGETS[$index]}"
    src="$ASSETS/${BRAND_SOURCES[$index]}"
    if [ -f "$DIST/$target" ] && [ -f "$src" ]; then
        cp "$src" "$DIST/$target"
    fi
    index=$((index + 1))
done

# Post-check (byte-level, so it cannot lie): the display brand must be fully
# replaced, and no double-encoded leftovers from earlier broken runs may exist.
# Plugin API globals and upstream URLs are exempt from the leftover check.
# Text files only: .gz/.br sidecars are Huffman streams where byte patterns
# match by chance (false positives), and their staleness is handled by the
# pack script regenerating them after this script runs.
LEFTOVER=0
while IFS= read -r -d '' f; do
    if perl -0777 -ne '$text = $_; $text =~ s{\b(?:window|globalThis)\.QwenPaw}{}g; $text =~ s{https?:[\\/]{2}[^"\x27<>[:space:]]*QwenPaw[^"\x27<>[:space:]]*}{}g; exit 1 if $text =~ /QwenPaw/' "$f"; then
        :
    else
        LEFTOVER=$((LEFTOVER + 1))
        echo "  non-API QwenPaw leftover: $f" >&2
    fi
done < <(find "$DIST" -type f \( -name '*.js' -o -name '*.html' -o -name '*.json' \) ! -name '*.map' -print0)
BAD_FILES=$(grep -rl $'\xC3\xA6\xC2\x96\xC2\xB0' "$DIST" --include='*.js' --include='*.html' --include='*.json' 2>/dev/null || true)
GOOD=$(grep -rl $'\xE6\x96\xB0\xE5\xB0\x8F\xE8\x9D\xB6' "$DIST" --include='*.js' --include='*.html' --include='*.json' 2>/dev/null | wc -l | tr -d ' ' || true)
STATUS="ok"
[ "$LEFTOVER" = "0" ] || STATUS="non-API QwenPaw leftover in $LEFTOVER file(s)"
[ -z "$BAD_FILES" ] || { STATUS="$STATUS; double-encoded brand in:"; echo "$BAD_FILES" | head -5 >&2; }
echo "Brand applied: $COUNT file(s) rewritten, favicon: $([ -f "$DIST/online.svg" ] && echo replaced || echo skipped), brand-bytes files: $GOOD, status: $STATUS"
[ "$LEFTOVER" = "0" ] && [ -z "$BAD_FILES" ]

# Cache-bust stage. Brand replacement happens AFTER the Vite build, so it
# changes chunk CONTENT without changing the content-hash FILENAME. Servers
# serve hashed assets with `cache-control: immutable`, so browsers that saw
# the pre-brand build keep rendering old copy (e.g. the login title) until
# the cache expires. Appending a brand version to every hashed-asset
# reference changes the cache key and forces a refetch on the next load.
# Bump BRAND_ASSET_VERSION whenever display-copy rules or an un-hashed brand
# asset change. The latter matters to long-lived desktop webview caches.
BRAND_ASSET_VERSION="${BRAND_ASSET_VERSION:-20261112-4}"
BUST_COUNT=0
while IFS= read -r -d '' f; do
    before=$(wc -c < "$f")
    perl -0777 -pi -e "s{((?:/assets/|\./)[A-Za-z0-9_.-]+-[A-Za-z0-9_-]{8}\.(?:js|css|png|svg|gif|webp|woff2?|ttf|wasm|json))(?!\?v=)}{\$1?v=$BRAND_ASSET_VERSION}g; s{(qwenpaw-avatar\.gif)(?:\?v=[A-Za-z0-9._-]+)?}{\$1?v=$BRAND_ASSET_VERSION}g" "$f"
    after=$(wc -c < "$f")
    [ "$before" != "$after" ] && BUST_COUNT=$((BUST_COUNT + 1))
done < <(find "$DIST" -type f \( -name '*.js' -o -name '*.html' \) ! -name '*.map' -print0)
echo "Cache-bust: asset references versioned as ?v=$BRAND_ASSET_VERSION in $BUST_COUNT file(s)"

#!/bin/bash
# Regression test for the build-output-only 新小蝶 brand overlay.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
FIXTURE_DIR="$(mktemp -d)"
trap 'rm -rf "$FIXTURE_DIR"' EXIT

printf '%s\n' \
  '<title>QwenPaw Console</title>' \
  '<a href="https://github.com/agentscope-ai/QwenPaw">QwenPaw source</a>' \
  '<script src="/assets/index-AbCdEfGh.js"></script>' \
  '<link href="/assets/ui-vendor-UvWxYzAb.css" rel="stylesheet">' \
  > "$FIXTURE_DIR/index.html"
printf '%s\n' \
  'window.QwenPaw = window.QwenPaw || {};' \
  'globalThis.QwenPaw.registerRoutes?.("demo", []);' \
  'console.log("Start QwenPaw", "https:\/\/github.com\/agentscope-ai\/QwenPaw");' \
  'const zh = () => import("./zh-CyyZDXKS.js");' \
  'const plain = "not-an-asset-reference.js";' \
  'const avatar = "/qwenpaw-avatar.gif";' \
  > "$FIXTURE_DIR/app.js"
cp "$REPO_ROOT/console/public/qwenpaw-avatar.gif" \
  "$FIXTURE_DIR/qwenpaw-avatar.gif"

bash "$SCRIPT_DIR/apply_brand.sh" "$FIXTURE_DIR"
bash "$SCRIPT_DIR/apply_brand.sh" "$FIXTURE_DIR"

grep -Fq '<title>新小蝶 Console</title>' "$FIXTURE_DIR/index.html"
grep -Fq '>新小蝶 source</a>' "$FIXTURE_DIR/index.html"
grep -Fq 'https://github.com/agentscope-ai/QwenPaw' "$FIXTURE_DIR/index.html"
grep -Fq 'window.QwenPaw = window.QwenPaw' "$FIXTURE_DIR/app.js"
grep -Fq 'globalThis.QwenPaw.registerRoutes' "$FIXTURE_DIR/app.js"
grep -Fq 'https:\/\/github.com\/agentscope-ai\/QwenPaw' "$FIXTURE_DIR/app.js"
grep -Fq 'Start 新小蝶' "$FIXTURE_DIR/app.js"

if grep -Fq 'agentscope-ai/新小蝶' "$FIXTURE_DIR/index.html" "$FIXTURE_DIR/app.js"; then
  echo "ERROR: upstream URL was rebranded" >&2
  exit 1
fi

# Cache-bust: hashed-asset references must carry the brand version once,
# stay idempotent across reruns, and leave non-asset strings untouched.
grep -Fq 'src="/assets/index-AbCdEfGh.js?v=' "$FIXTURE_DIR/index.html"
grep -Fq 'href="/assets/ui-vendor-UvWxYzAb.css?v=' "$FIXTURE_DIR/index.html"
grep -Fq 'import("./zh-CyyZDXKS.js?v=' "$FIXTURE_DIR/app.js"
grep -Fq '"not-an-asset-reference.js"' "$FIXTURE_DIR/app.js"
grep -Fq '"/qwenpaw-avatar.gif?v=' "$FIXTURE_DIR/app.js"
if grep -Fq '?v=?v=' "$FIXTURE_DIR/index.html" "$FIXTURE_DIR/app.js"; then
  echo "ERROR: cache-bust version applied twice" >&2
  exit 1
fi
if grep -Fq '\.js?v=[^"]*[A-Za-z0-9_-]\?v=' "$FIXTURE_DIR/index.html"; then
  echo "ERROR: cache-bust version malformed" >&2
  exit 1
fi

# The desktop sidebar renders this file directly. A valid GIF MIME type is not
# enough: the brand replacement must retain visible frame-to-frame motion.
python3 - \
  "$FIXTURE_DIR/qwenpaw-avatar.gif" \
  "$REPO_ROOT/scripts/pack/assets/brand-xinxiaodie-avatar.png" \
  "$REPO_ROOT/scripts/pack/assets/brand-xinxiaodie.png" <<'PY'
import sys

from PIL import Image, ImageChops

avatar = Image.open(sys.argv[1])
frames = []
for index in range(avatar.n_frames):
    avatar.seek(index)
    frames.append(avatar.convert("RGBA"))

if len(frames) < 2:
    raise SystemExit("ERROR: branded desktop avatar is a static single-frame GIF")
if not any(ImageChops.difference(frames[0], frame).getbbox() for frame in frames[1:]):
    raise SystemExit("ERROR: branded desktop avatar frames contain no visible motion")
frame_boxes = [frame.getchannel("A").getbbox() for frame in frames]
top_edges = [box[1] for box in frame_boxes if box is not None]
if max(top_edges) - min(top_edges) < 10:
    raise SystemExit("ERROR: branded desktop avatar motion is too subtle at sidebar size")

avatar_source = Image.open(sys.argv[2]).convert("RGBA")
full_icon = (
    Image.open(sys.argv[3])
    .convert("RGBA")
    .resize(avatar_source.size, Image.Resampling.LANCZOS)
)
if ImageChops.difference(avatar_source, full_icon).getbbox():
    raise SystemExit("ERROR: branded desktop avatar does not show the full mascot")
PY

echo "Brand overlay regression test passed"

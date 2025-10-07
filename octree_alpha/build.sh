# build.sh
#!/usr/bin/env bash
set -euo pipefail

BUILD_DIR="${1:-build}"
APP="octree_alpha_app"

# 1) enter or create build dir
mkdir -p "$BUILD_DIR"
cd "$BUILD_DIR"

# 2) configure once (only if CMake cache doesn't exist yet)
if [[ ! -f CMakeCache.txt ]]; then
  cmake ..
fi

# 3) build (works for single- and multi-config generators)
JOBS="$( (command -v sysctl >/dev/null && sysctl -n hw.ncpu) || (command -v nproc >/dev/null && nproc) || echo 4 )"
cmake --build . -j"$JOBS" --config Release

# 4) run the app (handles multi-config layouts)
BIN="./$APP"
[[ -x "./Release/$APP" ]] && BIN="./Release/$APP"
[[ -x "./Debug/$APP"   ]] && BIN="./Debug/$APP"

exec "$BIN"

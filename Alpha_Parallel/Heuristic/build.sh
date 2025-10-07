#!/usr/bin/env bash
# Idempotent build & run script for heuristica_refactor
set -Eeuo pipefail

APP="heuristica_app"
BUILD_DIR="build"
CONFIG="Release"   # For multi-config generators (e.g., Visual Studio, Xcode)
RUN_CTEST=0
DATA_ARG=""
JOBS=""

usage() {
  cat <<'USAGE'
Usage:
  ./build.sh [options] [DATA]

DATA:
  - Path to a single data file to run (e.g., ../test/data1.txt)
  - OR a directory containing multiple data files (e.g., ../test)

Options:
  -B, --build-dir DIR     Build directory (default: build)
  -c, --config NAME       Build config for multi-config generators (Release|Debug) (default: Release)
  -j, --jobs N            Parallel build jobs (default: auto-detect)
  -t, --ctest             Run ctest after building (uses tests created by CMake)
  -h, --help              Show this help

Examples:
  ./build.sh                              # build, then run app on all files in ../test if present, otherwise run ctest
  ./build.sh ../test/data1.txt            # build, then run app on one dataset
  ./build.sh ../test -j 8                 # build, then run app on every file in ../test with 8 build jobs
  ./build.sh -t                           # build, then run ctest (one test per file in test/)
  ./build.sh -B out -c Debug              # use custom build dir and Debug config
USAGE
}

# --- Parse args ---
while [[ $# -gt 0 ]]; do
  case "$1" in
    -B|--build-dir) BUILD_DIR="$2"; shift 2 ;;
    -c|--config)    CONFIG="$2"; shift 2 ;;
    -j|--jobs)      JOBS="$2"; shift 2 ;;
    -t|--ctest)     RUN_CTEST=1; shift ;;
    -h|--help)      usage; exit 0 ;;
    -*)
      echo "Unknown option: $1" >&2
      usage; exit 2 ;;
    *)
      # First non-option is treated as DATA (file or directory)
      if [[ -z "${DATA_ARG}" ]]; then
        DATA_ARG="$1"
      else
        echo "Unexpected extra argument: $1" >&2
        usage; exit 2
      fi
      shift ;;
  esac
done

# --- Enter or create build dir ---
mkdir -p "${BUILD_DIR}"
cd "${BUILD_DIR}"

# --- Configure (first time only) ---
if [[ ! -f CMakeCache.txt ]]; then
  cmake ..
fi

# --- Determine parallel build jobs ---
if [[ -z "${JOBS}" ]]; then
  if command -v sysctl >/dev/null 2>&1; then
    JOBS="$(sysctl -n hw.ncpu 2>/dev/null || echo 4)"
  elif command -v nproc >/dev/null 2>&1; then
    JOBS="$(nproc 2>/dev/null || echo 4)"
  else
    JOBS=4
  fi
fi

# --- Build ---
cmake --build . -j"${JOBS}" --config "${CONFIG}"

# --- Resolve app path (handles multi-config output layouts) ---
APP_PATH="./${APP}"
[[ -x "./${CONFIG}/${APP}" ]] && APP_PATH="./${CONFIG}/${APP}"
[[ -x "./Debug/${APP}"   ]] && APP_PATH="./Debug/${APP}"
[[ -x "./Release/${APP}" ]] && APP_PATH="./Release/${APP}"

if [[ ! -x "${APP_PATH}" ]]; then
  echo "Error: cannot find executable ${APP} (looked in ., ./Release, ./Debug, ./${CONFIG})" >&2
  exit 1
fi

# --- Helper to run app on a single file ---
run_one() {
  local file="$1"
  echo "==> ${APP} ${file}"
  "${APP_PATH}" "${file}"
}

# --- Decide what to run ---
ROOT_TEST_DIR="../test"

if [[ -n "${DATA_ARG}" ]]; then
  if [[ -d "${DATA_ARG}" ]]; then
    shopt -s nullglob
    found=0
    for f in "${DATA_ARG}"/*; do
      if [[ -f "$f" ]]; then
        run_one "$f"
        found=1
      fi
    done
    if [[ "$found" -eq 0 ]]; then
      echo "No files found in directory: ${DATA_ARG}" >&2
      exit 1
    fi
  elif [[ -f "${DATA_ARG}" ]]; then
    run_one "${DATA_ARG}"
  else
    echo "DATA path does not exist: ${DATA_ARG}" >&2
    exit 1
  fi
elif [[ "${RUN_CTEST}" -eq 1 ]]; then
  ctest --output-on-failure
else
  # Default: if ../test has files, run all of them; otherwise, run ctest
  if [[ -d "${ROOT_TEST_DIR}" ]]; then
    shopt -s nullglob
    files=( "${ROOT_TEST_DIR}"/* )
    if [[ "${#files[@]}" -gt 0 ]]; then
      for f in "${files[@]}"; do
        [[ -f "$f" ]] && run_one "$f"
      done
      exit 0
    fi
  fi
  ctest --output-on-failure
fi

#!/bin/sh
# Start the prebuilt one-device RoomCaptions package. No sudo or compiler.
set -eu
cd -- "$(dirname -- "$0")"
case "$(uname -s):$(uname -m)" in
  Linux:x86_64) ;;
  *) printf '%s\n' "This package targets x86-64 Linux. Use the source build for other platforms." >&2; exit 1 ;;
esac
if ! command -v python3 >/dev/null 2>&1 || ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
  printf '%s\n' "RoomCaptions requires Python 3.11 or newer." >&2
  exit 1
fi
flags=$(grep -m 1 '^flags' /proc/cpuinfo || true)
for feature in sse4_2 avx avx2 f16c fma bmi2; do
  if ! printf '%s\n' "$flags" | grep -qw "$feature"; then
    printf '%s\n' "This package needs a CPU with $feature support." >&2
    exit 1
  fi
done
case "${1-}" in -h|--help) exec python3 roomcaptions.py "$@" ;; esac
python3 setup_engine.py --download-model
exec python3 roomcaptions.py "$@"

#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
usage='Usage: ./install.sh [--relay | --remove-relay | --help]'
[[ $# -le 1 ]] || { echo "$usage" >&2; exit 2; }
case "${1-}" in
  --help) echo "$usage"; exit 0 ;;
  --remove-relay)
    .venv/bin/python -m docparse.integration remove
    echo 'Registrations removed. Remove the unpacked extension in Brave and restart OpenCode when idle.'
    exit 0 ;;
  --relay|'') ;;
  *) echo "$usage" >&2; exit 2 ;;
esac
command -v uv >/dev/null || { echo 'Install uv from https://docs.astral.sh/uv/ and retry.' >&2; exit 1; }
export UV_PROJECT_ENVIRONMENT="$PWD/.venv"
uv sync --locked --python 3.12 --no-dev --inexact
if [[ ${1-} == --relay ]]; then
  .venv/bin/python -m docparse.integration install
  printf 'Open brave://extensions and enable Developer mode. Load unpacked from %s/browser or reload it.\n' "$PWD"
  echo 'Restart OpenCode when idle. In a trusted project choose Build, then /models and Manual Relay.'
fi
.venv/bin/webagent --doctor
printf '\nLaunch documents with %q\n' "$PWD/.venv/bin/webagent"

#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
usage() {
  cat <<'HELP'
Usage: ./install.sh [--documents | --relay | --remove-relay | --uninstall | --help]
  --documents     Desktop app and terminal commands. Keep existing integrations.
  --relay         Also register the OpenCode plugin and Brave native host.
  --remove-relay  Unregister both integrations and keep the desktop app.
  --uninstall     Remove this installation. Keep the checkout and user data.
No option opens the setup menu. Non-interactive runs default to --documents.
HELP
}
[[ $# -le 1 ]] || { usage >&2; exit 2; }
mode=${1-}
if [[ -z "$mode" && -t 0 ]]; then
  printf '\nWebAgent · Linux setup for this user\n\n'
  printf '  1  Documents only — desktop app and terminal commands\n'
  printf '  2  Full WebAgent — also connect OpenCode and Brave\n'
  printf '  3  Uninstall WebAgent\n  q  Cancel\n\n'
  read -r -p 'Choose [1] ' choice || exit 1
  case "$choice" in
    1|'') mode=--documents ;;
    2) mode=--relay ;;
    3)
      read -r -p 'Remove installed launchers, managed environment and integrations? [y/N] ' answer
      [[ "$answer" == [yY] ]] || exit 0
      mode=--uninstall ;;
    q|Q) exit 0 ;;
    *) echo 'Choose 1, 2, 3 or q.' >&2; exit 2 ;;
  esac
fi
[[ -n "$mode" ]] || mode=--documents
case "$mode" in
  --help|-h) usage; exit 0 ;;
  --remove-relay|--uninstall|--documents|--relay) ;;
  *) usage >&2; exit 2 ;;
esac
[[ $OSTYPE == linux* ]] || { echo 'Desktop setup requires Linux.' >&2; exit 1; }
[[ ! -L .venv ]] || { echo 'Refusing to change a linked .venv.' >&2; exit 1; }
if [[ $mode == --uninstall || $mode == --remove-relay ]]; then
  if [[ "$mode" == --uninstall && ! -e .webagent-install.json ]]; then
    echo 'No managed installation here. For older relay registrations use --remove-relay.'
    exit 0
  fi
  [[ -x .venv/bin/python ]] || { echo 'Restore the environment with uv sync --locked --python 3.12 first.' >&2; exit 1; }
  exec .venv/bin/python -m docparse.desktop_install "${mode#--}"
fi
command -v uv >/dev/null || { echo 'Install uv from https://docs.astral.sh/uv/ and retry.' >&2; exit 1; }
command -v python3 >/dev/null || { echo 'Install python3 for Linux setup and the Brave host.' >&2; exit 1; }
export UV_PROJECT_ENVIRONMENT="$PWD/.venv"
created=existing
if [[ -e .venv ]]; then
  if ! .venv/bin/python -c 'import sys; sys.exit(sys.version_info[:2] != (3, 12))'; then
    echo 'Existing .venv needs Python 3.12. Use a separate checkout to keep it intact.' >&2
    exit 1
  fi
else
  created=new
fi
uv sync --locked --python 3.12 --no-dev --inexact
.venv/bin/python -m docparse.desktop_install "${mode#--}" "$created"

#!/usr/bin/env bash
# Exercise a disposable checkout and home, sharing only uv's downloads.
set -euo pipefail
cd "$(dirname "$0")/.."
base=$(mktemp -d)
trap 'rm -rf -- "$base"' EXIT
export UV_CACHE_DIR="${UV_CACHE_DIR:-$(uv cache dir)}"
export UV_PYTHON_INSTALL_DIR="${UV_PYTHON_INSTALL_DIR:-$(uv python dir)}"
export HOME="$base/clean home" XDG_CONFIG_HOME="$base/config" XDG_DATA_HOME="$base/data"
export XDG_RUNTIME_DIR="$base/run" XDG_STATE_HOME="$base/state" XDG_CACHE_HOME="$base/cache"
export PATH="$HOME/.local/bin:$PATH" QT_QPA_PLATFORM=offscreen
unset VIRTUAL_ENV UV_PROJECT_ENVIRONMENT
mkdir -pm700 "$HOME" "$XDG_RUNTIME_DIR" "$base/Web Agent" "$XDG_CONFIG_HOME/opencode"
cp -a install.sh uninstall.sh docparse browser pyproject.toml uv.lock .python-version "$base/Web Agent/"
cd "$base/Web Agent"
config="$XDG_CONFIG_HOME/opencode/opencode.json"
plugin="$XDG_CONFIG_HOME/opencode/plugins/webagent-manual"
host="$XDG_CONFIG_HOME/BraveSoftware/Brave-Browser/NativeMessagingHosts/org.webagent.queue.json"
apps="$XDG_DATA_HOME/applications"
entry="$apps/webagent-docparse.desktop"
bin="$HOME/.local/bin"
echo '{}' > "$config"
echo 'Personal note' > "$HOME/note.txt"

printf '1\n' | script -qec './install.sh' /dev/null
[[ -L "$bin/webagent" && -L "$bin/docparse" && ! -e "$plugin" && ! -e "$host" ]]
desktop-file-validate "$entry"
(cd "$HOME" && webagent --doctor)
.venv/bin/python - <<'PY'
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from docparse.gui import launch

def verify(app):
    app.processEvents()
    assert app.desktopFileName() == "webagent-docparse"
    assert not app.windowIcon().pixmap(48, 48).isNull()
    assert any(w.isVisible() for w in app.topLevelWidgets())
    app.closeAllWindows()
    return 0

with patch.object(QApplication, "exec", verify):
    assert launch([], False) == 0
PY
./install.sh --relay
./install.sh --relay
desktop-file-validate "$entry" "$apps/webagent-relay.desktop"
[[ -L "$bin/webagent-code" && -L "$bin/webagent-relay" && -s "$plugin/server.js" && -s "$host" ]]
./install.sh --remove-relay
[[ ! -e "$plugin" && ! -e "$host" && -x "$bin/webagent" ]]
./install.sh --relay
cp "$entry" "$base/entry"
echo '# local customization' >> "$entry"
if ./uninstall.sh; then exit 1; fi
[[ -s "$plugin/server.js" && -s "$host" ]]
grep -q customization "$entry"
cp "$base/entry" "$entry"
./uninstall.sh
./uninstall.sh
for item in .venv .webagent-install.json "$entry" "$apps/webagent-relay.desktop" "$plugin" "$host" "$bin"/{webagent,docparse,webagent-code,webagent-relay}; do
  [[ ! -e "$item" && ! -L "$item" ]]
done
[[ $(cat "$config") == '{}' && $(cat "$HOME/note.txt") == 'Personal note' ]]

uv sync --locked --python 3.12 --no-dev
echo unrelated > "$bin/webagent"
if ./install.sh --documents; then exit 1; fi
[[ $(cat "$bin/webagent") == unrelated && ! -e "$entry" ]]
mv "$bin/webagent" "$base/foreign"
.venv/bin/python -c 'from docparse.desktop_install import desktop; print(desktop(False, True), end="")' > "$entry"
cp "$entry" "$base/legacy"
./install.sh --documents
./uninstall.sh
cmp "$entry" "$base/legacy"
[[ -x .venv/bin/python && ! -L "$bin/webagent" ]]
echo 'Linux installer checks passed'

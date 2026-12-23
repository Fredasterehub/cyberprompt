#!/usr/bin/env bash
# Try the working copy in one CLI without installing anything:  harness/try.sh claude|codex|agy
set -euo pipefail
P=$(cd "$(dirname "${BASH_SOURCE[0]}")/../plugins/cyberprompt" && pwd)
"$P/bin/cyberprompt" on "${1:?claude, codex or agy}" >/dev/null
case "$1" in
  claude) exec claude --plugin-dir "$P" ;;
  codex)
    echo "Codex will say hook trust is bypassed: this session runs only the hook in $P."
    exec codex --no-daemon --dangerously-bypass-hook-trust -c "hooks.UserPromptSubmit=[{hooks=[{type=\"command\",command=\"python3 '$P/bin/cyberprompt' hook codex\",timeout=90,additionalContextLimit=5000}]}]" ;;
  agy) # agy reads plugins only as real folders inside a workspace
    W=$HOME/.cyberprompt/try-agy
    mkdir -p "$W/.agents/plugins/cyberprompt" && cp -r "$P/." "$W/.agents/plugins/cyberprompt/"
    [ -d "$W/.git" ] || git init -q "$W"
    echo "Rewrites appear in another pane with:  $P/bin/cyberprompt log --follow"
    cd "$W" && exec agy ;;
esac

#!/bin/sh
#
# Global SessionStart brief — project-agnostic knowledge-vault snapshot.
# Resolves the project's vault via the plugin's bin/find-vault.sh and prints its
# working memory so every session starts oriented. Injected into session
# context: keep it tiny.
#
# Defers to the project: if the repo defines its own SessionStart hook (a
# brief of its own), or the vault keeps no board and the checkout does not
# keep its work items in yw, no brief is printed here. A checkout that uses yw
# gets the brief without board rows: its work items are read with `yw ready`.
# What this plugin's session end did to the vault still reaches the session
# start then — the clone's fast-forward and the outcome lines (a conflict
# branch, a failed commit, held files, the inbox) — unless the project ends
# sessions with a hook of its own, in which case the session end never ran.
# A declared vault directory that does not exist (a vault repository not
# cloned yet) is no vault: it gets no brief, and the session end did nothing
# to it, so nothing of it is printed either.

set -u

# The plugin's own directory, from this script's place inside it.
PLUGIN_ROOT=$(cd "$(dirname "$0")/.." && pwd)

# Vault resolution lives in ONE place: bin/find-vault.sh (declared
# `Knowledge-base directory:` line, which it prints whether the directory exists
# or not, else a unique To DO.md + Decisions/ dir at depth 1 or under .claude/).
# A vault without a board file is found only through its declaration.
# None or ambiguous -> nothing to brief.
VAULT=$("$PLUGIN_ROOT/bin/find-vault.sh" 2>/dev/null) || exit 0
[ -z "$VAULT" ] && exit 0
BOARD="$VAULT/To DO.md"

# Whether the project in this directory runs a SessionStart hook of its own, read
# the way the capture reads it (vaultlib.project_owns): the shared
# .claude/settings.json parsed, never searched for the word, and a personal hook
# in the local settings never counted. Without python3 nothing can parse it, so the
# project owns nothing. Isolated (-I), so no module in the project's directory
# is imported in place of the standard library's.
project_briefs() {
    command -v python3 >/dev/null 2>&1 || return 1
    python3 -I -c 'import sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); import vaultlib
sys.exit(0 if vaultlib.project_owns(Path.cwd(), "SessionStart") else 1)' "$PLUGIN_ROOT/bin" 2>/dev/null
}

# Whether yw governs this directory, as yw's client answers it (vaultlib.uses_yw: a .yw.toml or
# .dibs.toml in it or a parent up to the top of the repository; in a linked worktree with none of
# its own, at the top of the main checkout). Without python3 nothing can answer, so the board stays
# the source.
checkout_uses_yw() {
    command -v python3 >/dev/null 2>&1 || return 1
    python3 -I -c 'import sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); import vaultlib
sys.exit(0 if vaultlib.uses_yw(Path.cwd()) else 1)' "$PLUGIN_ROOT/bin" 2>/dev/null
}
if checkout_uses_yw; then USES_YW=1; else USES_YW=""; fi

# Project ships its own SessionStart brief, or there is no board and no yw -> no brief of ours,
# only what the session end left. No vault directory at all -> no brief, and the session end
# left nothing: the outcome finds no vault (vaultlib.locate answers None) and prints nothing.
if project_briefs || [ ! -d "$VAULT" ] || { [ ! -f "$BOARD" ] && [ -z "$USES_YW" ]; }; then
    if command -v python3 >/dev/null 2>&1 && [ -z "${CLAUDE_NO_VAULT_TOOLS:-}" ]; then
        python3 "$PLUGIN_ROOT/bin/session_capture.py" --outcome 2>/dev/null
    fi
    exit 0
fi

echo "=== Knowledge-vault brief ($VAULT/) ==="

# A vault that is a repository of its own is brought up to date before anything below reads it:
# a fetch and a fast-forward, under the lock the session end takes, and a line saying why when it
# could not — never a merge or a rebase, so a session never starts inside one.
if command -v python3 >/dev/null 2>&1 && [ -z "${CLAUDE_NO_VAULT_TOOLS:-}" ]; then
    python3 "$PLUGIN_ROOT/bin/session_capture.py" --update 2>/dev/null
fi

# Board rows: never in a yw checkout, where the work items are not kept in a file.
if [ -z "$USES_YW" ]; then
    ITEMS=$(awk '
      /^## Now$/  { s = 1; next }
      /^## Next$/ { s = 2; next }
      /^## /      { s = 0 }
      s == 1 && /^- \[ \]/ && m < 8  { m++; print "[NOW]  " substr($0, 7) }
      s == 2 && /^- \[ \]/ && n < 3  { n++; print "[NEXT] " substr($0, 7) }
    ' "$BOARD" | cut -c1-200)
    if [ -n "$ITEMS" ]; then
        echo "$ITEMS"
    else
        # Board uses its own section scheme — surface its shape instead of nothing.
        echo "[BOARD] sections: $(grep -E '^## ' "$BOARD" | sed 's/^## //' | head -4 | paste -sd '·' -)"
    fi
fi

last_journal=$(ls -1 "$VAULT/Journal/"*.md 2>/dev/null | sort | tail -1)
[ -n "${last_journal:-}" ] && echo "[JOURNAL]  latest: $(basename "$last_journal" .md)"

last_decision=$(ls -1 "$VAULT/Decisions/"*.md 2>/dev/null | grep -viE '(readme| MOC)' | sort | tail -1)
[ -n "${last_decision:-}" ] && echo "[DECISION] latest: $(basename "$last_decision" .md)"

# Prose that stopped matching the code, sessions nobody journaled, notes that did not merge and
# whether the vault has a copy off this machine — a cache and local reads, so none of it waits — and
# a search index of the project's own, started in the background the first time.
if command -v python3 >/dev/null 2>&1 && [ -z "${CLAUDE_NO_VAULT_TOOLS:-}" ]; then
    python3 "$PLUGIN_ROOT/bin/vault_check.py" --brief 2>/dev/null
    python3 "$PLUGIN_ROOT/bin/session_capture.py" --brief 2>/dev/null
    python3 "$PLUGIN_ROOT/bin/vault_search.py" ensure --detach 2>/dev/null
fi

# Work filed against a shared project board outlives the session that filed it —
# a move waiting on a deploy, an action that needs a person before it can run —
# and nobody goes looking for it. The queue's own command prints those lines for
# whichever repository this project is, reading its database and never the
# network, and prints nothing when that repository has no outstanding work (or is
# one the queue does not carry), so the lines appear only when there is something
# to say. Nothing here is allowed to break a session start: no queue, no node, no
# origin remote, or a command that fails — all of them stay silent. The queue is
# the `board-queue` command ($BOARD_QUEUE_CLI names another one), looked up on the
# search path and then where the shims are installed.
QUEUE="${BOARD_QUEUE_CLI:-$(command -v board-queue 2>/dev/null || echo "$HOME/.local/bin/board-queue")}"
if [ -x "$QUEUE" ] && [ -z "${CLAUDE_NO_VAULT_TOOLS:-}" ] && command -v node >/dev/null 2>&1; then
    # Any form the remote takes — ssh, https, with or without the .git suffix —
    # down to owner/name, lower-cased because that is how the queue stores it.
    REPO=$(git remote get-url origin 2>/dev/null \
        | tr '[:upper:]' '[:lower:]' \
        | sed -e 's#/*$##' -e 's#\.git$##' \
        | sed -n 's#^.*github\.com[:/]\([^/][^/]*/[^/][^/]*\)$#\1#p')
    if [ -n "${REPO:-}" ]; then
        "$QUEUE" brief --repo "$REPO" 2>/dev/null || true
    fi
fi

if [ -n "$USES_YW" ]; then
    echo "(Work items: yw ready · commands: /vault:decision /vault:journal /vault:wiki-sync)"
else
    echo "(Board: $BOARD · commands: /vault:todo /vault:decision /vault:journal /vault:wiki-sync)"
fi
exit 0

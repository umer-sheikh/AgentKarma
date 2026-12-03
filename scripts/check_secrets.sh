#!/usr/bin/env bash
# Pre-commit guard: refuse to commit anything that looks like an API key or a .env file.
set -euo pipefail
staged=$(git diff --cached --name-only --diff-filter=ACM)
if echo "$staged" | grep -qE '(^|/)\.env$'; then echo "refusing to commit .env" >&2; exit 1; fi
if [ -n "$staged" ] && git diff --cached -U0 | grep -E '^\+' | grep -qE 'sk-ant-[A-Za-z0-9_-]{10,}|ANTHROPIC_API_KEY=[^ ]{10,}'; then
  echo "refusing to commit: staged diff contains what looks like an API key" >&2; exit 1
fi

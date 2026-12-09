#!/usr/bin/env bash
# Put BriefReady on a PUBLIC GitHub repo, with real commit history, in one go.
# Needs: git, and the GitHub CLI (https://cli.github.com) logged in with `gh auth login`.
# Usage:  ./publish.sh briefready            (repo name; creates it under your account)
set -euo pipefail
cd "$(dirname "$0")"
NAME="${1:-briefready}"
git rev-parse --git-dir >/dev/null 2>&1 || { git init -q -b main; }
git config user.name  >/dev/null || { echo "Set your name first:  git config user.name \"Your Name\""; exit 1; }
git config user.email >/dev/null || { echo "Set your email first: git config user.email you@example.com"; exit 1; }
python3 eval.py                      # never publish a red build
git add -A
git diff --cached --quiet || git commit -m "Update BriefReady"
if git remote get-url origin >/dev/null 2>&1; then
  git push -u origin main
else
  gh repo create "$NAME" --public --source=. --remote=origin --push
fi
echo; echo "Repository: $(gh repo view --json url -q .url)"
echo "Next: deploy it (see DEPLOY.md), then run  python scripts/smoke_deployed.py <your-url>"
echo "Do NOT rewrite or backdate history: judges compare commit dates with the competition rules."

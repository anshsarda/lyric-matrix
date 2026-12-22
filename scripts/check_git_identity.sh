#!/usr/bin/env bash
# Make sure this repo commits and pushes as your personal GitHub account.
#
#   ./scripts/check_git_identity.sh <github-user> <personal-email> ["Your Name"]          report only
#   ./scripts/check_git_identity.sh <github-user> <personal-email> ["Your Name"] --fix    set repo-local values
#
# --fix only ever writes to this repo's .git/config. Your global config is not touched.
set -euo pipefail
cd "$(dirname "$0")/.."

FIX=no
ARGS=()
for arg in "$@"; do
  if [ "$arg" = "--fix" ]; then FIX=yes; else ARGS+=("$arg"); fi
done
if [ "${#ARGS[@]}" -lt 2 ]; then
  sed -n '2,8p' "$0"
  exit 2
fi
USERNAME="${ARGS[0]}"
EMAIL="${ARGS[1]}"
NAME="${ARGS[2]:-$USERNAME}"

if [ "$(git rev-parse --show-toplevel 2>/dev/null)" != "$(pwd -P)" ]; then
  echo "This folder is not its own git repo yet. Run: git init -b main" >&2
  exit 1
fi

PROBLEMS=0
problem() { echo "  PROBLEM: $1"; PROBLEMS=$((PROBLEMS + 1)); }

echo "Commit identity"
echo "  global email:  $(git config --global user.email || echo '(none)')"
if [ "$FIX" = yes ]; then
  git config --local user.name "$NAME"
  git config --local user.email "$EMAIL"
  # Makes git ask for, and store, credentials for this account separately from any other.
  git config --local credential.https://github.com.username "$USERNAME"
fi
CURRENT="$(git config user.email || true)"
echo "  used here:     $(git config user.name || true) <$CURRENT>"
[ "$CURRENT" = "$EMAIL" ] || problem "commits here would use '$CURRENT', not '$EMAIL'. Run again with --fix."
if git rev-parse -q --verify HEAD >/dev/null; then
  OTHERS="$(git log --format='%ae%n%ce' | sort -u | grep -vxF -e "$EMAIL" -e noreply@github.com || true)"
  [ -z "$OTHERS" ] || problem "existing commits use: $(echo "$OTHERS" | tr '\n' ' ')"
fi

echo "Remote"
if URL="$(git remote get-url --push origin 2>/dev/null)"; then
  echo "  origin:        $(echo "$URL" | sed -E 's#://[^/@]+@#://#')"     # hide any embedded token
  OWNER="$(echo "$URL" | sed -E 's#^.*[:/]([^/:]+)/[^/]+$#\1#')"
  [ "$(echo "$OWNER" | tr A-Z a-z)" = "$(echo "$USERNAME" | tr A-Z a-z)" ] \
    || problem "origin belongs to '$OWNER', not '$USERNAME'."
else
  echo "  origin:        (not set yet)"
fi

echo "Credentials"
echo "  git helper:    $(git config credential.helper || echo '(none)')"
if command -v gh >/dev/null; then
  LOGIN="$(gh api user --jq .login 2>/dev/null || true)"
  echo "  gh account:    ${LOGIN:-(not logged in)}"
  [ -z "$LOGIN" ] || [ "$LOGIN" = "$USERNAME" ] || problem "gh is using '$LOGIN'. Run: gh auth switch --user $USERNAME"
fi
if [[ "${URL:-}" == git@* || "${URL:-}" == ssh://* ]]; then
  HOST="$(echo "$URL" | sed -E 's#^(ssh://)?([^@]+@)?([^:/]+).*#\3#')"
  WHO="$(ssh -o BatchMode=yes -T "git@$HOST" 2>&1 | sed -nE 's/^Hi ([^!]+)!.*/\1/p' || true)"
  echo "  ssh key is:    ${WHO:-(could not tell)}"
  [ -z "$WHO" ] || [ "$WHO" = "$USERNAME" ] || problem "your SSH key logs in as '$WHO'. Use an HTTPS remote or a host alias."
fi

echo "Secrets"
for file in config.yaml data/spotify_token.json; do
  if git ls-files --error-unmatch "$file" >/dev/null 2>&1; then
    problem "$file is tracked by git. Run: git rm --cached $file"
  fi
done
echo "  config.yaml and data/ checked"

echo
if [ "$PROBLEMS" -eq 0 ]; then
  echo "Good to push."
else
  echo "$PROBLEMS problem(s). Do not push yet."
  exit 1
fi

#!/usr/bin/env bash
set +x
set -euo pipefail
export LC_ALL=C

mode="${1:---tracked}"
if (( $# > 1 )) || [[ "$mode" != --tracked && "$mode" != --staged && "$mode" != --untracked ]]; then
  echo "Usage: scan-secrets.sh [--tracked | --staged | --untracked]" >&2
  exit 2
fi

repo_root=$(git rev-parse --show-toplevel 2>/dev/null) || {
  echo "Refusing to run: current directory is not inside a git repository." >&2
  exit 2
}
cd "$repo_root"

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

cat > "$tmp/patterns" <<'EOF_PATTERNS'
sk-ant-api[0-9]{2}-[A-Za-z0-9_-]{80,}
sk-or-v1-[a-f0-9]{56,}
sk-proj-[A-Za-z0-9_-]{40,}
AKIA[0-9A-Z]{16}
ghp_[A-Za-z0-9]{36}
glpat-[A-Za-z0-9_-]{20}
[0-9]{8,10}:AA[A-Za-z0-9_-]{33}
-----BEGIN ((RSA|DSA|EC|OPENSSH|ENCRYPTED|PGP) )?PRIVATE KEY( BLOCK)?-----
EOF_PATTERNS

case "$mode" in
  --staged)
    git diff --cached --no-renames --name-only --diff-filter=ACMT -z -- > "$tmp/files"
    ;;
  --untracked)
    git ls-files -z --cached --others --exclude-standard > "$tmp/files"
    ;;
  --tracked)
    git ls-files -z --cached > "$tmp/files"
    ;;
esac

scan_batch() {
  set -- -- "$@"
  case "$mode" in
    --staged) set -- --cached "$@" ;;
    --untracked) set -- --untracked --no-exclude-standard "$@" ;;
  esac

  {
    status=0
    git --literal-pathspecs grep -I -E -n -z -o --no-color --no-column \
      --no-textconv -f "$tmp/patterns" "$@" 2>"$tmp/errors" || status=$?
    if (( status > 1 )) || [[ -s "$tmp/errors" ]]; then
      echo "Credential scan failed while reading repository files." >&2
      exit 2
    fi
  } | while IFS= read -r -d '' path && IFS= read -r -d '' line && IFS= read -r token; do
    [[ "$token" == AKIAIOSFODNN7EXAMPLE ]] && continue
    [[ "$line" =~ ^[0-9]+$ ]] || exit 2
    while IFS= read -r pattern; do
      if [[ "$path" =~ $pattern ]]; then
        path='[redacted path]'
        break
      fi
    done < "$tmp/patterns"
    printf '%q:%s: <REDACTED CREDENTIAL>\n' "$path" "$line"
  done >> "$tmp/findings"
}

scanned=0
batch=()
while IFS= read -r -d '' file; do
  if [[ "$mode" != --staged && ( ! -f "$file" || -L "$file" ) ]]; then
    continue
  fi
  batch+=("$file")
  scanned=$((scanned + 1))
  if (( ${#batch[@]} == 64 )); then
    scan_batch "${batch[@]}"
    batch=()
  fi
done < "$tmp/files"
if (( ${#batch[@]} )); then
  scan_batch "${batch[@]}"
fi

if [[ -s "$tmp/findings" ]]; then
  cat "$tmp/findings" >&2
  cat >&2 <<'MSG'

A possible credential appears in the files above.

  1. Revoke it now - assume it is already public.
  2. Remove it from the file and use an environment variable instead.
  3. If it was already committed, rewriting history is not enough on its own.

MSG
  exit 1
fi

echo "No credentials found in $scanned files."

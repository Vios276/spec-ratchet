#!/bin/sh
# Print the code state of the working tree as a git tree hash.
#
# The hash covers staged changes, unstaged changes, and untracked files that
# git does not ignore. It is built in a temporary index, so the real index and
# the working tree are left untouched. The feature's bookkeeping files
# (tasks.md, progress.md, _impl/) are left out, so marking a task done does not
# change the hash.
#
# Usage (from the directory that holds specs/): code-state.sh <feature>
# Compare two states with: git diff --stat <hash1> <hash2>
set -eu

[ $# -eq 1 ] || { echo "usage: code-state.sh <feature>" >&2; exit 2; }
spec="specs/$1"

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export GIT_INDEX_FILE="$tmp/index"

git read-tree HEAD
git add -A -- :/
git rm -r -q --cached --ignore-unmatch -- \
  "$spec/tasks.md" "$spec/progress.md" "$spec/_impl"
git write-tree

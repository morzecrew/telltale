#!/bin/sh
# Print the CHANGELOG.md section that tag vX.Y.Z releases. Fails when
# plugin.json names another version or the section is missing or empty.
set -eu

tag=${1:?usage: scripts/release-notes.sh vX.Y.Z}
version=${tag#v}
cd "$(dirname "$0")/.."

manifest=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["version"])' plugin/.claude-plugin/plugin.json)
if [ "$manifest" != "$version" ]; then
  echo "tag $tag, but plugin/.claude-plugin/plugin.json says $manifest" >&2
  exit 1
fi

notes=$(awk -v head="## [$version] - " '
  index($0, head) == 1 { on = 1; next }
  /^## \[/ || /^\[[^]]+\]: / { on = 0 }
  on' CHANGELOG.md | sed '/./,$!d')
if [ -z "$(printf '%s' "$notes" | tr -d '[:space:]')" ]; then
  echo "CHANGELOG.md has no \"## [$version] - YYYY-MM-DD\" section with entries" >&2
  exit 1
fi
printf '%s\n' "$notes"

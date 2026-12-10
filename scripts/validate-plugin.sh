#!/usr/bin/env bash
# Validate the plugin and the marketplace. The plugin's one allowed warning is
# that claude.ai refuses a plugin with a bin/ folder: telltale is for Claude
# Code, which puts bin/ on the Bash tool's PATH so agents run `telltale` bare.
# Any other warning fails, as --strict would.
set -euo pipefail
claude=${CLAUDE:-claude}
out=$($claude plugin validate plugin 2>&1) || { echo "$out"; exit 1; }
echo "$out"
warnings=$(printf '%s\n' "$out" | sed -n 's/^⚠ Found \([0-9]*\) warnings\{0,1\}:$/\1/p')
if [ -n "$warnings" ] && { [ "$warnings" != 1 ] || ! printf '%s\n' "$out" | grep -q '❯ bin: claude.ai refuses'; }; then
  echo "plugin validation: a warning other than the bin/ one" >&2
  exit 1
fi
$claude plugin validate --strict .claude-plugin/marketplace.json

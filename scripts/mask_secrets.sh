#!/usr/bin/env bash
# filename: scripts/mask_secrets.sh
# [SECRET-READ-GUARD-1] S7-CORE-85 Lane ORCH4 (dream DR-2026-12-16-2): the masker a credential file is read through.
#   cat .env | bash scripts/mask_secrets.sh          grep -n MEDPLUM .env | bash scripts/mask_secrets.sh
# stdin → stdout, line by line: every value is replaced by `****` and its length, its key kept —
#   KEY=value / export KEY=value / key: value      → KEY=****(5)
#   "key": "value"                                 → "key": "****(5)"
#   a grep prefix (`.env:3:` / `3:` / `3-`) is kept in front of the line it prefixes
#   a line of one long token (≥ 16 characters, no space)  → ****(n)
# Blank lines and `#` comments pass unchanged. Nothing is written but stdout; exit 0.
set -u
LC_ALL=C awk '
function mask(v,   n) { n = length(v); return "****(" n ")" }
{
  line = $0; pre = ""
  if (match(line, /^[^[:space:]:=]+:[0-9]+[:-]/) || match(line, /^[0-9]+[:-]/)) {
    pre = substr(line, 1, RLENGTH); line = substr(line, RLENGTH + 1)
  }
  if (line ~ /^[[:space:]]*$/ || line ~ /^[[:space:]]*#/) { print pre line; next }
  if (match(line, /^[[:space:]]*"[^"]+"[[:space:]]*:[[:space:]]*/)) {
    k = substr(line, 1, RLENGTH); v = substr(line, RLENGTH + 1)
    sub(/,[[:space:]]*$/, "", v); gsub(/^"|"$/, "", v)
    print pre k "\"" mask(v) "\""; next
  }
  if (match(line, /^[[:space:]]*(export[[:space:]]+)?[A-Za-z_][A-Za-z0-9_.-]*[[:space:]]*[=:][[:space:]]*/)) {
    k = substr(line, 1, RLENGTH); v = substr(line, RLENGTH + 1)
    if (v == "") { print pre k; next }
    print pre k mask(v); next
  }
  if (line !~ /[[:space:]]/ && length(line) >= 16) { print pre mask(line); next }
  print pre line
}'

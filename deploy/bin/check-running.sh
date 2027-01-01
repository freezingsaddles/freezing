#!/usr/bin/env bash
#
# Fail if any of the named containers is down or keeps restarting.
#
# "docker compose up -d" succeeds once a container has started, and "restart:
# always" then hides one that exits at startup. Let the containers settle, so
# a single restart while a dependency comes up is forgiven, then expect each to
# run through the watch period without another.
#
# The output goes to a public GitHub Actions log, so name the log stream to read
# rather than printing the container's logs.
#
# Usage: check-running.sh CONTAINER...

set -euo pipefail

settle="${SETTLE_SECONDS:-30}"
watch="${WATCH_SECONDS:-30}"

inspect() {
  local value
  # A missing container still prints a blank line, so drop the output on failure.
  value="$(docker inspect --type container --format "$1" "$2" 2>/dev/null)" || value=missing
  echo "$value"
}

sleep "$settle"
before=()
for name in "$@"; do before+=("$(inspect '{{.RestartCount}}' "$name")"); done
sleep "$watch"

failed=0
i=0
for name in "$@"; do
  status="$(inspect '{{.State.Status}}' "$name")"
  after="$(inspect '{{.RestartCount}}' "$name")"
  if [ "$status" != running ] || [ "$after" != "${before[$i]}" ]; then
    echo "FAILED: $name is not staying up (status: $status, restarts: $after). See its stream in the logspout log group."
    failed=1
  else
    echo "OK: $name is running"
  fi
  i=$((i + 1))
done
exit "$failed"

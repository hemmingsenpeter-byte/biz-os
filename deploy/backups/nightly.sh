#!/usr/bin/env bash
# The scheduled backup: pause the writers, run backup.sh, always start them again, and
# tell the console how it went. backup.sh refuses to run while anything can still write.
set +x
set -euo pipefail
umask 077
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
HERE="$(cd "$(dirname "$0")" && pwd)"
ENV_FILE="${BIZ_ENV_FILE:-$HERE/../.env}"
COMPOSE_FILE="${BIZ_COMPOSE_FILE:-$HERE/../docker-compose.yml}"
WRITERS=(biz-worker biz-api docuseal)

say() { printf '%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*"; }

dc() {
  local files=(-f "$COMPOSE_FILE")
  if [[ -n "${BIZ_COMPOSE_OVERRIDE_FILE:-}" ]]; then
    files+=(-f "$BIZ_COMPOSE_OVERRIDE_FILE")
  fi
  docker compose "${files[@]}" --env-file "$ENV_FILE" "$@"
}

# Only what is running now is started again, so a service you stopped stays stopped.
running="$(dc ps --services --status running 2>/dev/null)" || {
  say "backup FAILED: cannot reach Docker" >&2
  exit 1
}
stopped=()
for service in "${WRITERS[@]}"; do
  if grep -qx -- "$service" <<<"$running"; then stopped+=("$service"); fi
done

resumed=
resume() {
  [[ -z "$resumed" ]] || return 0
  resumed=1
  if ((${#stopped[@]})); then
    dc start "${stopped[@]}" >/dev/null 2>&1 || {
      say "could not start ${stopped[*]} again: start them by hand" >&2
      return 1
    }
  fi
}
trap resume EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

result=failed
status=1
if ((${#stopped[@]} == 0)) || dc stop "${stopped[@]}" >/dev/null 2>&1; then
  if bash "$HERE/backup.sh"; then
    result=ok
    status=0
  fi
else
  say "cannot stop the writers" >&2
fi
resume || status=1

# The console shows a failed or missed backup. A backup that worked but could not be
# reported still counts as a failure here: someone has to look at one of the two.
dc run --rm --no-deps -T biz-api biz backup-report --"$result" >/dev/null 2>&1 || {
  say "the backup result ($result) could not be recorded" >&2
  status=1
}
if ((status == 0)); then say "backup $result"; else say "backup $result" >&2; fi
exit "$status"

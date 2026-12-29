#!/bin/bash
# The initial server listens only on a private socket. A failed bootstrap
# leaves an explicit interlock, never a network-accessible blank root login.
set -euo pipefail
data=/var/lib/mysql
pending="$data/.bootstrap-pending"
if [ -e "$pending" ]; then
  echo "Incomplete MySQL initialization. Inspect the local volume before retrying." >&2
  exit 1
fi
if [ ! -d "$data/mysql" ]; then
  if [ -n "$(ls -A "$data")" ]; then
    echo "Unexpected contents in the MySQL data directory." >&2
    exit 1
  fi
  touch "$pending"
  chown mysql:mysql "$data"
  mysqld --user=mysql --initialize-insecure --datadir="$data"
  socket=/var/run/mysqld/bootstrap.sock
  mysqld --user=mysql --datadir="$data" --socket="$socket" --skip-networking --mysqlx=OFF &
  bootstrap=$!
  client=(mysql --protocol=socket --socket="$socket" --user=root)
  for i in {1..60}; do
    if "${client[@]}" -e 'SELECT 1' >/dev/null 2>&1; then break; fi
    kill -0 "$bootstrap"
    sleep 1
  done
  # Keep authentication and shutdown on the same local session.
  { cat /bootstrap/00-development.sql /bootstrap/01-test-database.sql; echo 'SHUTDOWN;'; } |
    "${client[@]}" 2>/dev/null
  wait "$bootstrap"
  unlink "$pending"
fi
exec docker-entrypoint.sh "$@"

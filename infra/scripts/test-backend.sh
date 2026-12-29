#!/bin/sh
# Project-owned Linux runtime for hosts without WSL localhost forwarding.
set -eu
if [ ! -x /runtime/tools/bin/uv ]; then
  python -m pip install --disable-pip-version-check --root-user-action=ignore --timeout 30 --retries 1 --target /runtime/tools uv==0.12.19 &
  installer=$!
  trap 'kill "$installer" 2>/dev/null || true; exit 143' TERM INT
  wait "$installer"
  trap - TERM INT
fi
# Create the environment on the named volume, keeping the source read-only.
uv=/runtime/tools/bin/uv
if [ ! -x /runtime/venv/bin/python ]; then
  "$uv" venv --no-python-downloads /runtime/venv
fi
. /runtime/venv/bin/activate
"$uv" sync --active --frozen --cache-dir /runtime/cache --link-mode copy --no-python-downloads --project /workspace/backend
exec /runtime/venv/bin/python -B -m pytest --compose-services -o cache_dir=/runtime/pytest-cache "$@"

"""Render the staging template from a protected, non-secret deployment inventory."""

import argparse
import json
import re
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[1] / "compose.staging.yaml"


def render(inventory):
    inventory = inventory.resolve(strict=True)
    values = json.loads(inventory.read_text(encoding="utf-8"))
    template = TEMPLATE.read_text(encoding="utf-8")
    if not isinstance(values, dict):
        raise ValueError("Expected a deployment object")
    fields = set(re.findall(r"@([A-Z0-9_]+)@", template))
    if set(values) != fields - {"DEPLOYMENT_FILE"}:
        raise ValueError("Unexpected or missing deployment fields")
    values["DEPLOYMENT_FILE"] = inventory.as_posix()
    for key in ("APP_CONFIG_FILE", "D12_APPROVAL_FILE", "RELEASE_ROOT", "PERSISTENT_ROOT"):
        path = Path(values[key])
        if not path.is_absolute() or ".." in path.parts:
            raise ValueError("Absolute deployment paths required")
        values[key] = path.as_posix()
    release = Path(values["RELEASE_ROOT"])
    persistent = Path(values["PERSISTENT_ROOT"])
    if persistent.is_relative_to(release) or release.is_relative_to(persistent):
        raise ValueError("Release and persistent roots must be independent")
    for key in ("APP_IMAGE", "NGINX_IMAGE"):
        if not re.fullmatch(r"[a-z0-9.\-/:_]+@sha256:[0-9a-f]{64}", values[key]):
            raise ValueError("Pinned images required")
    port = values["STAGING_HTTP_PORT"]
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("Invalid HTTP port")
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", values["STAGING_PROJECT"]):
        raise ValueError("Invalid project name")
    if not re.fullmatch(r"[a-zA-Z0-9_.:-]+", values["WORKER_STREAM"]):
        raise ValueError("Invalid stream")
    # All tokens occupy double-quoted YAML scalars. Reject Compose interpolation.
    if any("$" in str(value) for value in values.values()):
        raise ValueError("Interpolation is forbidden")
    return re.sub(
        r"@([A-Z0-9_]+)@",
        lambda match: json.dumps(str(values[match[1]]), ensure_ascii=False)[1:-1],
        template,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        content = render(args.inventory)
        with args.output.open("x", encoding="utf-8") as output:
            output.write(content)
    except (OSError, ValueError, TypeError):
        parser.error("Deployment input invalid or output unavailable")

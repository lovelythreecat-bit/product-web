"""Fail-closed entrypoint for the operator-enabled staging Compose profile."""

import json
import os
import re
import sys
from pathlib import Path, PurePosixPath, PureWindowsPath


def independent_roots(release, persistent):
    def parse(value):
        cls = PureWindowsPath if re.match(r"^[A-Za-z]:", value) else PurePosixPath
        path = cls(value)
        if not path.is_absolute() or ".." in path.parts:
            raise ValueError("absolute_deployment_roots_required")
        return path

    release, persistent = parse(release), parse(persistent)
    if (
        release == persistent
        or release.is_relative_to(persistent)
        or persistent.is_relative_to(release)
    ):
        raise ValueError("persistent_root_overlaps_release")


def main():
    try:
        from app.config import load_runtime_settings

        settings = load_runtime_settings()
        if (
            settings.mode != "staging"
            or settings.test_only
            or not settings.storage_persistent
            or settings.storage_root != Path("/persistent/storage")
        ):
            raise ValueError("staging_only")
        deployment = json.loads(Path("/run/d12/deployment.json").read_text(encoding="utf-8"))
        release, persistent = deployment["RELEASE_ROOT"], deployment["PERSISTENT_ROOT"]
        independent_roots(release, persistent)
        approval = json.loads(Path("/run/d12/approval.json").read_text())
        if (
            approval.get("approved") is not True
            or not approval.get("approval_ref")
            or approval.get("release_root") != release
            or approval.get("persistent_root") != persistent
            or not all(
                approval.get(key)
                for key in ("environment", "rpo", "rto", "backup_schedule", "monitoring_ref")
            )
        ):
            raise ValueError("D12_approval_required")
        root = settings.storage_root
        if (
            not root.is_absolute()
            or not root.is_dir()
            or (root / ".restore-isolated.json").exists()
        ):
            raise ValueError("persistent_root_unavailable_or_isolated")
        if not sys.argv[1:]:
            raise ValueError("command_required")
    except Exception:
        print('{"code":"staging_start_refused"}', file=sys.stderr)
        return 1
    os.execvp(sys.argv[1], sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main())

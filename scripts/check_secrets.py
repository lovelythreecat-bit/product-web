"""Check staged blobs by default. Print paths and rule names only, never matching text."""

import argparse
import ipaddress
import re
import subprocess
import sys
from pathlib import Path

PRIVATE = re.compile(
    r"(?:^|/)(?:\.env(?:\..+)?|\.feima-keys|\.local-data|secrets?|private-config)(?:/|$)"
    r"|(?:^|/)alipay-(?:private|profile)[^/]*\.json$"
    r"|\.(?:pem|key|pfx|p12|jks|kdbx|sqlite3?(?:-wal|-shm)?|dump|sql\.gz|zip|rar|7z|tar\.gz)$",
    re.I,
)
RULES = {
    "private key": rb"-----BEGIN (?:RSA |EC |OPENSSH |ENCRYPTED )?PRIVATE KEY-----",
    "provider token": rb"(?<![\w-])(?:gh[pousr]_|github_pat_|sk-(?:proj-)?|xox[baprs]-|"
    rb"AKIA|ASIA|AKID|LTAI|AIza|glpat-)[\w-]{16,}",
    "authorization": rb"(?i)\bbearer\s+[a-z0-9._/-]{24,}",
    "literal credential": rb"""(?ix)
        \b(?:app_text_service_encryption_key|api[_-]?key|service_key|client_secret|
        access_token|private_key|secret_access_key|password|passwd)['"]?\s*[:=]\s*
        (?:['"][^'"\n]{10,}['"]|[a-z0-9_+/-]{20,}={0,2}(?:\s|$))""",
    "payment environment": rb"(?m)^\s*(?:export\s+)?APP_ALIPAY\s*=",
    "deployment path": rb"/(?:srv|opt)/[a-zA-Z0-9_-]+/(?:backups|releases|config)/|/etc/nginx/ssl[/]",
}
# Redis URLs can contain a password without a username.
DATABASE = re.compile(rb"""(?i)\b[\w+.-]+://[^/\s:'"@]*:[^/\s'"@]+@([^/:\s'"?#@]+)""")
ADDRESS = re.compile(rb"(?<![\w.])(?:[0-9]{1,3}\.){3}[0-9]{1,3}(?![\w.])")


def git(*args):
    return subprocess.check_output(["git", *args])


def findings(name, data):
    if PRIVATE.search(name) and name not in (".env.example", "backend/.env.example"):
        yield "private file or archive"
    if b"\0" in data[:8192]:
        return
    fixture = name.startswith(("backend/tests/", "frontend/tests/"))
    # Ignore only the paired HTML autocomplete hints in Vue template expressions.
    if name.endswith(".vue"):
        data = re.sub(rb"'new-password'\s*:\s*'current-password'", b"", data)
    for rule, pattern in RULES.items():
        if rule == "literal credential" and fixture:
            # Exact test placeholders are common, real PEM/provider rules still apply.
            matches = re.finditer(pattern, data)
            if all(re.search(rb"(?i)test|dummy|fake|fixture|example|mock|sentinel", m[0])
                   for m in matches):
                continue
        if re.search(pattern, data):
            yield rule
    for match in DATABASE.finditer(data):
        if match[1].lower() not in (b"127.0.0.1", b"localhost"):
            yield "remote inline password"
            break
    for match in ADDRESS.finditer(data):
        try:
            if ipaddress.ip_address(match[0].decode()).is_global:
                yield "public IPv4 literal"
                break
        except ValueError:
            continue


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worktree", action="store_true", help="check pending working files")
    args = parser.parse_args()
    if args.worktree:
        raw = git("ls-files", "-mo", "--exclude-standard", "-z")
    else:
        raw = git("diff", "--cached", "--name-only", "--diff-filter=ACMRT", "-z")
    failures = 0
    for path in sorted(set(raw.split(b"\0")) - {b""}):
        name = path.decode()
        if args.worktree:
            if not Path(name).is_file():
                continue
            data = Path(name).read_bytes()
        else:
            data = git("cat-file", "blob", ":" + name)
        for issue in findings(name, data):
            print(f"{name!r} - {issue}", file=sys.stderr)
            failures += 1
    return int(bool(failures))


if __name__ == "__main__":
    sys.exit(main())

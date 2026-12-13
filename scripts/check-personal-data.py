"""Fail if tracked files contain personal data: GUIDs (subscription/tenant/object IDs), emails, public IPs.

Usage: python scripts/check-personal-data.py   (also run by tests/test_personal_data.py)
Allowed GUIDs live in scripts/personal-data-allowlist.txt (built-in Azure role IDs etc.).
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GUID = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b")
IPV4 = re.compile(r"(?<![\d.])(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?![\d.])")
SAFE_EMAIL_DOMAINS = ("example.com", "example.test", "example.net", "example.org", "store.example",
                      "retail-test.example.com", "b.co", "x.net", "users.noreply.github.com")
SKIP_SUFFIXES = {".png", ".jpg", ".ico", ".svg", ".woff", ".woff2", ".zip", ".xlsx"}


def allowed_guids():
    path = ROOT / "scripts" / "personal-data-allowlist.txt"
    return {line.split("#")[0].strip().lower() for line in path.read_text().splitlines() if line.split("#")[0].strip()}


def is_placeholder_guid(value):
    # 0000..., aaaaaaaa-..., 11111111-... style fakes
    return re.match(r"^([0-9a-f])\1{7}-", value) is not None


def is_public_ip(match):
    a, b, c, d = (int(x) for x in match.groups())
    if any(part > 255 for part in (a, b, c, d)):
        return False
    if a in (0, 10, 127) or (a == 169 and b == 254) or (a == 172 and 16 <= b <= 31) or (a == 192 and b == 168):
        return False
    if (a, b, c) in ((203, 0, 113), (198, 51, 100), (192, 0, 2)) or (a == 168 and b == 63):
        return False
    return not (b == 0 and c == 0) and a >= 20  # skip version-like strings such as 1.2.3.4


def scan():
    allow = allowed_guids()
    tracked = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    findings = []
    for name in filter(None, tracked.split("\0")):
        path = ROOT / name
        if path.suffix.lower() in SKIP_SUFFIXES or name == "scripts/personal-data-allowlist.txt" or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for number, line in enumerate(text.splitlines(), 1):
            for match in GUID.finditer(line):
                value = match.group(0).lower()
                if value not in allow and not is_placeholder_guid(value):
                    findings.append((name, number, "GUID " + value[:8] + "..."))
            for match in EMAIL.finditer(line):
                if not match.group(0).lower().endswith(SAFE_EMAIL_DOMAINS):
                    findings.append((name, number, "email ***" + match.group(0)[match.group(0).index("@"):]))
            for match in IPV4.finditer(line):
                if is_public_ip(match) and "version" not in line.lower() and "pip" not in line.lower():
                    findings.append((name, number, "public IP"))
    return findings


def main():
    findings = scan()
    for name, number, kind in findings:
        print(f"{name}:{number}: {kind}")
    if findings:
        print("Personal data found. Use placeholders or env vars and keep real values local-only.", file=sys.stderr)
        return 1
    print("No personal data found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

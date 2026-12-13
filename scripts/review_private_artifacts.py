"""Digest-bound, individually approved no-fix OS risks for this private lab only."""

APPROVED_DIGEST = "sha256:c75b58fd75345061180d6187230d1c1ec5667c6a9884e2f1cb2d1d3330c82c87"
APPROVED_WEB_DIGEST = "sha256:27c2fbd2b215ad3485934a4e0b8f4bc7c4a6ec5c94cd7840e413d6c32da3dfcf"
UTIL_LINUX = {
    "bsdutils", "libblkid1", "liblastlog2-2", "libmount1", "libsmartcols1",
    "libuuid1", "login", "mount", "util-linux",
}
DISPOSITIONS = {
    "CVE-2026-76642": UTIL_LINUX,
    "CVE-2026-78408": UTIL_LINUX,
    "CVE-2026-78409": UTIL_LINUX,
    "CVE-2026-78410": UTIL_LINUX,
    "CVE-2026-54369": {"libacl1"},
    "CVE-2025-69720": {"libncursesw6", "libtinfo6", "ncurses-base", "ncurses-bin"},
    "CVE-2026-119373": {"libsqlite3-0"},
    "CVE-2026-119374": {"libsqlite3-0"},
    "CVE-2026-119379": {"libsqlite3-0"},
    "CVE-2026-107494": {"libssl3t64", "openssl", "openssl-provider-legacy"},
    "CVE-2026-124709": {"libssl3t64", "openssl", "openssl-provider-legacy"},
    "CVE-2026-16742": {"libsystemd0", "libudev1"},
    "CVE-2026-9538": {"perl-base"},
}


def accepted_lab_finding(kind, result_type, finding):
    return (
        kind == "image"
        and result_type == "debian"
        and finding.get("Severity") == "HIGH"
        and not finding.get("FixedVersion", "").strip()
        and finding.get("PkgName") in DISPOSITIONS.get(finding.get("VulnerabilityID"), set())
    )


def require_approved_digest(report, expected=APPROVED_DIGEST):
    digests = report.get("Metadata", {}).get("RepoDigests", [])
    if expected not in {APPROVED_DIGEST, APPROVED_WEB_DIGEST} or not any(digest.endswith("@" + expected) for digest in digests):
        raise ValueError("Individual lab dispositions do not cover this image digest.")

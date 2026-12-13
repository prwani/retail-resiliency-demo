import unittest

from scripts.review_private_artifacts import (
    APPROVED_DIGEST, APPROVED_WEB_DIGEST, accepted_lab_finding, require_approved_digest,
)


class LabArtifactRiskTests(unittest.TestCase):
    def test_only_exact_no_fix_os_disposition_is_accepted(self):
        finding = {"VulnerabilityID": "CVE-2026-119373", "Severity": "HIGH",
                   "PkgName": "libsqlite3-0"}
        self.assertTrue(accepted_lab_finding("image", "debian", finding))
        for mutation in ({"Severity": "CRITICAL"}, {"FixedVersion": "3.50"},
                         {"PkgName": "unreviewed"}, {"VulnerabilityID": "CVE-NEW"}):
            with self.subTest(mutation=mutation):
                self.assertFalse(accepted_lab_finding("image", "debian", finding | mutation))
        self.assertFalse(accepted_lab_finding("image", "python-pkg", finding))
        self.assertFalse(accepted_lab_finding("functions", "pip", finding))

    def test_changed_or_missing_digest_requires_new_review(self):
        require_approved_digest({"Metadata": {"RepoDigests": ["registry/orders@" + APPROVED_DIGEST]}})
        for report in ({}, {"Metadata": {"RepoDigests": ["registry/orders@sha256:other"]}}):
            with self.subTest(report=report), self.assertRaises(ValueError):
                require_approved_digest(report)

    def test_web_only_disposition_requires_exact_new_digest_not_other_roles(self):
        report = {"Metadata": {"RepoDigests": ["registry/web@" + APPROVED_WEB_DIGEST]}}
        require_approved_digest(report, APPROVED_WEB_DIGEST)
        with self.assertRaises(ValueError):
            require_approved_digest(report)
        with self.assertRaises(ValueError):
            require_approved_digest(report, "sha256:unapproved")

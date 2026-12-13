import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import fake_ids  # noqa: F401  (sets fake env IDs before retail imports)
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from retail.release import package_functions, render_orders


ROOT = Path(__file__).resolve().parent.parent


class PrivateHistoryPlanTests(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location(
            "private_boundaries", ROOT / "scripts" / "private_plan_boundaries.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.review = module.private_boundaries
        self.address = "azurerm_linux_web_app.history[0]"
        self.values = {
            "public_network_access_enabled": False, "https_only": True,
            "ftp_publish_basic_authentication_enabled": False,
            "webdeploy_publish_basic_authentication_enabled": False,
            "auth_settings_v2": [{"auth_enabled": True, "require_authentication": True,
                                 "require_https": True}],
        }
        self.plan = {
            "variables": {key: {"value": value} for key, value in {
                "subscription_id": fake_ids.HUB_SUBSCRIPTION_ID,
                "location": "swedencentral", "network_mode": "private"}.items()},
            "planned_values": {"root_module": {"resources": [
                {"address": self.address, "mode": "managed", "values": self.values}]}},
            "resource_changes": [{"address": self.address, "change": {"actions": ["update"]}}],
        }

    def test_explicit_history_scope_supports_partial_plan_without_weakening_default(self):
        resources, _ = self.review(self.plan, history_activation=True)
        self.assertIn(self.address, resources)
        with self.assertRaises(KeyError):
            self.review(self.plan)

    def test_history_scope_refuses_other_mutations_replacement_or_creation(self):
        for address, actions in [
            ("azurerm_linux_web_app.retail[0]", ["update"]),
            (self.address, ["create"]), (self.address, ["delete", "create"]),
        ]:
            with self.subTest(address=address, actions=actions), self.assertRaises(ValueError):
                self.plan["resource_changes"][0] = {"address": address, "change": {"actions": actions}}
                self.review(self.plan, history_activation=True)

    def test_narrow_scope_still_refuses_public_access_and_disabled_authentication(self):
        self.values["public_network_access_enabled"] = True
        with self.assertRaises(ValueError):
            self.review(self.plan, history_activation=True)
        self.values["public_network_access_enabled"] = False
        self.values["auth_settings_v2"][0]["require_authentication"] = False
        with self.assertRaises(ValueError):
            self.review(self.plan, history_activation=True)


class FunctionsStorageIdentityTests(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location(
            "reconcile_functions_storage", ROOT / "scripts" / "reconcile-private-functions-storage.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.reconcile = module.identity_settings
        self.settings = {
            "AzureWebJobsStorage": "AccountName=nsretailb8fa09func;AccountKey=synthetic-test-value",
            "AzureWebJobsStorage__accountName": "nsretailb8fa09func",
            "AzureWebJobsStorage__credential": "managedidentity",
            "AzureWebJobsStorage__clientId": fake_ids.FUNCTIONS_IDENTITY_CLIENT_ID,
            "AzureWebJobs.publish_outbox.Disabled": "true",
            "AzureWebJobs.fulfill_order.Disabled": "true",
            "unrelated-setting": "preserve",
        }

    def test_removes_only_overriding_connection_and_can_be_replayed(self):
        result = self.reconcile(self.settings)
        self.assertNotIn("AzureWebJobsStorage", result)
        self.assertEqual(result, {key: value for key, value in self.settings.items()
                                  if key != "AzureWebJobsStorage"})
        self.assertEqual(self.reconcile(result), result)

    def test_refuses_unrecognized_connection_or_changed_activation_identity_boundary(self):
        for changes in [
            {"AzureWebJobsStorage": "AccountName=another-account;AccountKey=synthetic-test-value"},
            {"AzureWebJobsStorage": "@Microsoft.KeyVault(SecretUri=synthetic)"},
            {"AzureWebJobsStorage__clientId": "another-identity"},
            {"AzureWebJobs.publish_outbox.Disabled": "false"},
            {"AzureWebJobs.fulfill_order.Disabled": "false"},
        ]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.reconcile({**self.settings, **changes})

    def test_explicit_enabled_phase_preserves_both_active_triggers_but_refuses_a_mixed_phase(self):
        enabled = {**self.settings, "AzureWebJobs.publish_outbox.Disabled": "false",
                   "AzureWebJobs.fulfill_order.Disabled": "false"}
        self.assertNotIn("AzureWebJobsStorage", self.reconcile(enabled, enable_fulfillment=True))
        with self.assertRaises(ValueError):
            self.reconcile({**enabled, "AzureWebJobs.fulfill_order.Disabled": "true"},
                           enable_fulfillment=True)


class FunctionsPublicationTests(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location(
            "verify_private_functions", ROOT / "scripts" / "verify-private-functions.py")
        verifier = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(verifier)
        self.verify = verifier.verify_record
        self.record = {"id": "deployment", "status": 4, "complete": True, "active": True}
        self.functions = [
            {"name": "app/" + name, "properties": {
                "isDisabled": True, "config": {"bindings": [{"type": binding}]}}}
            for name, binding in [("fulfill_order", "serviceBusTrigger"), ("publish_outbox", "timerTrigger")]
        ]

    def test_completed_exact_deployment_requires_both_indexed_disabled_bindings(self):
        self.assertEqual(len(self.verify(self.record, self.functions, "deployment")), 2)
        with self.assertRaisesRegex(ValueError, "Both expected"):
            self.verify(self.record, self.functions[:1], "deployment")
        self.functions[0]["properties"]["isDisabled"] = False
        with self.assertRaisesRegex(ValueError, "trigger still disabled"):
            self.verify(self.record, self.functions, "deployment")

    def test_submission_incomplete_or_unrelated_deployment_is_not_publication(self):
        for changes in [{"status": 202}, {"complete": False}, {"active": False}, {"id": "other"}]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.verify({**self.record, **changes}, self.functions, "deployment")


class FunctionsPackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "retail").mkdir()
        (self.root / "retail" / "__init__.py").write_text("", encoding="utf-8")
        (self.root / "function_app.py").write_text("app = None\n", encoding="utf-8")
        (self.root / "host.json").write_text('{"version":"2.0"}', encoding="utf-8")
        (self.root / "orders.db").write_bytes(b"synthetic database must not be packaged")
        self.wheels = self.root / "wheels"
        self.wheels.mkdir()
        self.lock = self.root / "requirements.lock"
        self.output = self.root / "functions.zip"

    def wheel(self, members, platform="py3-none-any"):
        path = self.wheels / f"example-1.0-{platform}.whl"
        with zipfile.ZipFile(path, "w") as archive:
            for name, value in members.items():
                archive.writestr(name, value)
        self.lock.write_text(
            f"example==1.0 --hash=sha256:{hashlib.sha256(path.read_bytes()).hexdigest()}\n", encoding="utf-8")
        return path

    def test_hash_verified_dependencies_land_at_host_root_and_build_is_reproducible(self):
        self.wheel({"example/__init__.py": "value = 1",
                    "example-1.0.data/purelib/shared.py": "value = 2"})
        with patch("zipfile.sys.platform", "win32"):
            first = package_functions(self.wheels, self.output, self.lock, self.root)
        with patch("zipfile.sys.platform", "linux"):
            second = package_functions(self.wheels, self.output, self.lock, self.root)
        self.assertEqual(first["sha256"], second["sha256"])
        with zipfile.ZipFile(self.output) as archive:
            names = archive.namelist()
            self.assertIn("function_app.py", names)
            self.assertIn("host.json", names)
            self.assertIn(".python_packages/lib/site-packages/shared.py", names)
            self.assertNotIn("orders.db", names)
            self.assertEqual(archive.read("requirements.txt"), self.lock.read_bytes())

    def test_missing_or_corrupted_wheel_cannot_replace_existing_release(self):
        wheel = self.wheel({"example.py": "original"})
        self.output.write_bytes(b"previous release")
        wheel.write_bytes(b"corrupted")
        with self.assertRaisesRegex(ValueError, "corrupted wheel"):
            package_functions(self.wheels, self.output, self.lock, self.root)
        self.assertEqual(self.output.read_bytes(), b"previous release")
        wheel.unlink()
        with self.assertRaisesRegex(ValueError, "Missing reviewed"):
            package_functions(self.wheels, self.output, self.lock, self.root)

    def test_incompatible_native_or_path_traversal_wheel_is_rejected(self):
        self.wheel({"example.pyd": "Windows binary"}, "cp312-cp312-win_amd64")
        with self.assertRaisesRegex(ValueError, "not Linux"):
            package_functions(self.wheels, self.output, self.lock, self.root)
        for wheel in self.wheels.glob("*.whl"):
            wheel.unlink()
        self.wheel({"../../unexpected.txt": "not allowed"})
        with self.assertRaisesRegex(ValueError, "Unsafe wheel member"):
            package_functions(self.wheels, self.output, self.lock, self.root)
        self.assertFalse(self.output.exists())


class OrdersManifestTests(unittest.TestCase):
    def test_renderer_uses_real_digest_identity_dns_and_config_without_tls_private_material(self):
        outputs = {key: {"value": value} for key, value in {
            "intended_subscription_id": fake_ids.HUB_SUBSCRIPTION_ID,
            "orders_ingress": {"hostname": "orders.retail.internal", "subnet_name": "ingress",
                               "private_ip": "10.40.11.10"},
            "identity_contract": {"orders": {"client_id": "11111111-1111-4111-8111-111111111111"}},
            "image_contract": {"orders": "unit.azurecr.io/retail-orders@sha256:" + "a" * 64},
            "runtime_configuration": {"orders": {
                "RETAIL_ENV": "azure", "RETAIL_ALLOWED_HOSTS": "orders.retail.internal",
                "RETAIL_INTERNAL_CA_CERT": "public certificate\nwith newlines"}},
        }.items()}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "orders.yaml"
            render_orders(outputs, path)
            text = path.read_text()
            self.assertNotIn("REPLACE_", text)
            self.assertIn('image: "unit.azurecr.io/retail-orders@sha256:', text)
            self.assertIn("type: LoadBalancer", text)
            config = json.loads(text.rsplit("\n---\n", 1)[1])
            self.assertEqual(config["data"], outputs["runtime_configuration"]["value"]["orders"])
            self.assertNotIn("kind: Ingress\n", text)
            outputs["image_contract"]["value"]["orders"] = "unit.azurecr.io/retail-orders:latest"
            with self.assertRaisesRegex(ValueError, "immutable"):
                render_orders(outputs, path)


@unittest.skipUnless(shutil.which("pwsh"), "PowerShell 7 is needed for the deployment-gate tests")
class PreparationGateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.package = self.directory / "functions.zip"
        self.package.write_bytes(b"hash-check fixture; never uploaded")
        self.checksum = hashlib.sha256(self.package.read_bytes()).hexdigest()
        self.release = json.loads((ROOT / "scripts" / "release-evidence.example.json").read_text())
        self.release.update({key: True for key, value in self.release.items() if isinstance(value, bool)})
        self.release.update({"evidence_reference": "unit-test only", "functions_package_sha256": self.checksum,
                             "easyauth_probe_passed": False, "purchase_fulfillment_probe_passed": False})
        identity = "11111111-1111-4111-8111-111111111111"
        self.config = {
            "network_mode": "private", "subscription_id": fake_ids.HUB_SUBSCRIPTION_ID,
            "tenant_id": identity, "database_admin_object_id": identity, "api_auth_client_id": identity,
            "customer_jwt_audience": identity, "database_admin_name": "",
            "mysql_directory_identity_id": "unit-test-only", "api_audience": "api://unit-test",
            "catalog_order_base_url": "https://orders.internal",
            "aks_admin_group_object_ids": [identity], "functions_package_sha256": self.checksum,
            "image_digests": {role: "sha256:" + "a" * 64 for role in
                              ["web", "history", "orders", "profile", "payment"]},
        }

    def run_gate(self, stage):
        config, release = self.directory / "config.json", self.directory / "evidence.json"
        config.write_text(json.dumps(self.config), encoding="utf-8")
        release.write_text(json.dumps(self.release), encoding="utf-8")
        return subprocess.run([shutil.which("pwsh"), "-NoLogo", "-NoProfile", "-File",
            str(ROOT / "scripts" / "prepare-deployment.ps1"), "-NetworkMode", "private",
            "-Stage", stage, "-ConfigurationFile", str(config), "-ReleaseManifest", str(release),
            "-FunctionsPackage", str(self.package)], capture_output=True, text=True, timeout=30)

    def test_bootstrap_does_not_require_artifacts_secrets_schema_or_live_business_probes(self):
        for key in ["functions_package_sha256", "image_digests"]:
            self.config.pop(key)
        for key in ["easyauth_probe_passed", "purchase_fulfillment_probe_passed", "functions_package_verified",
                    "database_principals_granted", "synthetic_schemas_initialized", "customer_oidc_secret_ready"]:
            self.release[key] = False
        result = self.run_gate("infrastructure")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Missing application/identity configuration: database_admin_name", result.stderr)

    def test_release_checks_real_package_but_leaves_live_probes_for_acceptance(self):
        self.config.update({"provision_application_containers": True, "configure_secret_bindings": True})
        result = self.run_gate("release")
        self.assertIn("Missing application/identity configuration: database_admin_name", result.stderr)
        self.package.write_bytes(b"tampered")
        result = self.run_gate("release")
        self.assertIn("package bytes do not match", result.stderr)

    def test_acceptance_rejects_missing_live_probe_evidence(self):
        result = self.run_gate("acceptance")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Unmet release gate: easyauth_probe_passed", result.stderr)


@unittest.skipUnless(shutil.which("pwsh"), "PowerShell 7 is needed for saved-plan guard tests")
class DeploymentPlanGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for folder in ["scripts", "infra", ".azure"]:
            (self.root / folder).mkdir()
        shutil.copyfile(ROOT / "scripts" / "deploy-retail.ps1", self.root / "scripts" / "deploy-retail.ps1")
        (self.root / "scripts" / "prepare-deployment.ps1").write_text("$global:LASTEXITCODE = 0\n")
        (self.root / ".azure" / "deployment-plan.md").write_text(
            "Status: Validated\nValidation scope: retail-infrastructure\n"
            "Validated by: azure-validate (isolated unit fixture; not live evidence)\n")
        self.config = {
            "subscription_id": fake_ids.HUB_SUBSCRIPTION_ID,
            "tenant_id": "11111111-1111-4111-8111-111111111111", "network_mode": "public",
            "location": "swedencentral", "name": "testretail",
            "image_digests": {"web": "sha256:" + "a" * 64, "orders": "sha256:" + "b" * 64},
            "allowed_public_cidrs": ["203.0.113.8/32", "198.51.100.8/32"],
            "configure_secret_bindings": False, "provision_application_containers": False,
            "enable_application_runtime": False, "enable_fulfillment": False, "support_enabled": False,
        }
        self.saved = {"variables": {key: {"value": value} for key, value in self.config.items()},
                      "resource_changes": [{"change": {"actions": ["create"]}}]}
        self.plan = self.root / "saved.tfplan"
        self.plan.write_bytes(b"unit fixture, not a real Terraform plan")
        self.checksum = hashlib.sha256(self.plan.read_bytes()).hexdigest()

    def run_deploy(self, checksum=None):
        (self.root / "config.json").write_text(json.dumps(self.config))
        (self.root / "saved.json").write_text(json.dumps(self.saved, sort_keys=True))
        trace = self.root / "trace.txt"
        trace.write_text("")
        env = dict(os.environ, RETAIL_GUARD_FIXTURE=str(self.root),
                   RETAIL_GUARD_HASH=checksum or self.checksum)
        result = subprocess.run([shutil.which("pwsh"), "-NoLogo", "-NoProfile", "-Command", r"""
$ErrorActionPreference = 'Stop'
function az {
    $global:LASTEXITCODE = 0
    '{"id":"' + $env:HUB_SUBSCRIPTION_ID + '","tenantId":"11111111-1111-4111-8111-111111111111","state":"Enabled"}'
}
function terraform {
    $global:LASTEXITCODE = 0
    [IO.File]::AppendAllText("$env:RETAIL_GUARD_FIXTURE\trace.txt", "$($args[1])`n")
    if ($args[1] -eq 'init' -and $args -notcontains '-backend-config=use_azuread_auth=true') {
        throw 'Lost Terraform argument forwarding.'
    }
    if ($args[1] -eq 'show') { Get-Content "$env:RETAIL_GUARD_FIXTURE\saved.json" -Raw }
}
& "$env:RETAIL_GUARD_FIXTURE\scripts\deploy-retail.ps1" -NetworkMode public -Stage infrastructure `
    -ConfigurationFile "$env:RETAIL_GUARD_FIXTURE\config.json" -ReleaseManifest 'mock evidence' `
    -BackendResourceGroup 'mock backend' -BackendStorageAccount 'mockaccount' `
    -BackendContainer 'mockcontainer' -BackendKey 'mock.tfstate' `
    -PlanFile "$env:RETAIL_GUARD_FIXTURE\saved.tfplan" -Apply -ApprovedPlanSha256 $env:RETAIL_GUARD_HASH
"""], capture_output=True, text=True, timeout=30, env=env)
        return result, trace.read_text().splitlines()

    def test_only_exact_reviewed_plan_reaches_mock_apply_with_full_terraform_arguments(self):
        result, calls = self.run_deploy()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, ["init", "validate", "show", "apply"])

    def test_hash_scope_release_flag_and_delete_mismatch_never_reach_apply(self):
        cases = ["hash", "subscription", "release-flag", "replacement", "wrong-scope", "unvalidated"]
        for case in cases:
            with self.subTest(case=case):
                original = json.loads(json.dumps(self.saved))
                if case == "subscription":
                    self.saved["variables"]["subscription_id"]["value"] = "22222222-2222-4222-8222-222222222222"
                elif case == "release-flag":
                    self.saved["variables"]["enable_fulfillment"]["value"] = True
                elif case == "replacement":
                    self.saved["resource_changes"][0]["change"]["actions"] = ["delete", "create"]
                elif case == "wrong-scope":
                    (self.root / ".azure" / "deployment-plan.md").write_text(
                        "Status: Validated\nValidation scope: state-bootstrap\nValidated by: azure-validate\n")
                elif case == "unvalidated":
                    (self.root / ".azure" / "deployment-plan.md").write_text("Status: Planning\n")
                result, calls = self.run_deploy("0" * 64 if case == "hash" else None)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertNotIn("apply", calls)
                self.saved = original


if __name__ == "__main__":
    unittest.main()

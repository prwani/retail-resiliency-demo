# Private retail test deployment

## Current scope: user-directed Terraform workload removal

Status: Terraform workload deleted, verified 2026-12-01 04:54:35 UTC;
all VM deployment/import work stopped. Custom-role preservation exception below.
The user requested deletion of Terraform-deployed Azure resources to reduce costs,
while keeping Bicep and all common resources unchanged. The coordinator reviewed
the exact DELETE/KEEP inventory before deletion and requested retaining both reusable
custom role definitions and the runner's stale workload peering. The live-role
preservation exception discovered afterward is recorded below.

DELETE is limited to subscription `<HUB_SUBSCRIPTION_ID>`,
resource group `nsretailb8fa09-private-rg`: 124 ARM-listed resources plus nested
children, including the unimported operator-created Windows/Linux DCRs.
The empty Recovery Services vault was deleted first. The exact workload RG delete
was then accepted; AKS/ACA perform their own managed-child cleanup. No
`terraform destroy`, state write, policy deviation, Key Vault purge, Bicep mutation
or tenant-object mutation is authorized or performed by this teardown.
The user subsequently approved permanent purge of only `nsretailb8fa09-foundry`;
its exact deleted-account ID was verified in subscription <HUB_SUBSCRIPTION_ID> before the call.
The inventory checksum (UTF-8 normalized line endings) is
`7bbce788f0d42fd8fdb7ad1afb76e38d3d4cd205d2e2708559157e0bae250e90`.

KEEP all of Bicep subscription `<WORKLOAD_SUBSCRIPTION_ID>`, the shared
`retail-shared-identity-rg/retail-mysql-directory` UAMI and its Graph permissions,
all Entra applications/tenant objects, all of `nsretailb8fa09-state-rg` and
`nsretailb8fa09-runner-rg`. The runner's private state PE/DNS/VNet/NAT are the retained
backend access path; runner remains deallocated. These KEEP resources incur some
residual storage/network cost. The coordinator requested keeping custom definitions
`<GUID>` and
`<GUID>`; however, both now return 404 after their
sole assignable RG disappeared. No explicit role-definition deletion or scope
widening was performed. Their exact reusable definitions are archived in
`docs/terraform-retained-custom-roles.json`, not claimed as live resources.

Every listed Bicep resource was checked for Terraform-ID references, including
identity dictionary keys, app settings (scanned in memory only), EasyAuth, Front
Door origins, ACR PE connections, private DNS links, peerings and cross-subscription
roles. No Bicep dependency targets the DELETE set; Bicep MySQL explicitly attaches
the shared KEEP identity. No backup protected items or locks were found.
The two abandoned state-import grants were removed, with zero runner roles
verified in both subscriptions before resource deletion. The state-only import,
remaining-state retry, runtime roles and VM deployment never resumed.

The retained tfstate now references deleted resources and is not a live inventory.
Old saved plans/outputs/URLs and the restart commands below are historical and must
not be used. Follow [the teardown/redeploy record](../docs/terraform-pause-restart.md)
after fresh deployment approval, state reconciliation and validation.

Post-removal verification: workload and both service-managed RGs return 404;
zero resources remain in all three scopes. All 124 reviewed workload ARM entries
and nine inventoried managed children are removed.
`foundry-agent/serviceAssociationLinks/legionservicelink`
had `allowDelete=false`, linked type `Microsoft.App/environments`. Microsoft documents
that a soft-deleted Foundry account retains its agent subnet environment until
purged. User-approved exact-account purge returned success; Azure removed the SAL
asynchronously, without any SAL/delegation bypass. The original RG delete had
stopped; its remaining eleven resources were rechecked against the reviewed list
and exact RG deletion completed on retry. The deleted-AKS-principal
VNet role assignment is gone; no removed-principal/workload-scope roles remain.
See the teardown record for the exact deletion inventory, former SAL and role IDs,
reservations and official reference.

Bicep's 169 resource IDs, recorded metadata states/identities and all RBAC match the
pre-delete baseline; its five VMs remain deallocated/Succeeded. Shared UAMI and its
MySQL attachment unchanged. State/runner resources and backend container retained,
zero runner assignments in both subscriptions, runner deallocated. Both protected
Key Vaults remain soft-deleted with unchanged reservation dates: `nsretailb8fa09-vault`
until 2027-03-01 03:38:42 UTC; `nsretailb8fa09-wmsrk` until 2026-12-08 03:38:42 UTC.
Neither was purged. Foundry is absent from the deleted-account listing.
This is metadata/power preservation, not business or
Azure Resource Health proof. CLI wait success was contradicted by direct ARM;
the final authoritative workload-RG 404, empty scoped lists and orphan-role
cleanup were checked instead. Full preservation has the explicit archived-role
exception, not an all-KEEP-items success claim.

## Historical scope: approved primary loyalty and WMS VM deployment

Status: Validated.
Execution: Approved targeted state-only config-driven DCR imports before deployment-write access; no resource mutation permitted in the import plan.
Approval: user requested deployment in both Terraform and Bicep setups;
this session owns only Terraform subscription <HUB_SUBSCRIPTION_ID>, Sweden Central.
Source: approved prwani-vm-loyalty-wms-asr branch, 31c7567, integrated locally.
Primary Windows/IIS/.NET/SQL loyalty with AHUB and Linux/PostgreSQL16 WMS;
enable vm_workloads only. No secondary standby, ASR or DR execution.
Running primary VM estimate: approximately USD605/month, including three
approved private endpoints for dedicated workload vaults.
Plan: inspect exact source/design and current state; verify policy, quota,
images, private access and least-privilege bootstrap; validate a scoped saved
plan; apply only approved primary resources; verify apps/database/integration;
remove temporary access and re-pause/deallocate affected compute.
Stop/report policy, quota, image or known DNS SOA authorization blockers;
no exemptions/exclusion tags, secrets, Graph grants or auth.py changes.
User browser verification is Firefox only. Use approved package feeds.
Execution evidence and exact resource list are pending source inspection.
2026-11-30 preflight: inspected exact source commit e72b93c without modifying
the source branch or accessing another worktree. Terraform SQL VM registration
only sets AHUB and does not enable SQL Server Entra authentication; the SQL
bootstrap exits zero if external-user creation fails despite the API requiring
managed-identity SQL access. WMS first-boot provisioning assumes a separately
attached data disk already exists, and its schema has no application table
grants. WMS UI and orders/profile integration are not implemented in this source.
These are source-readiness blockers, not observed Azure deployment failures.
No VM creation, restart, temporary grant, Terraform apply or state change occurred.
Coordinator confirmed the hold and assigned repairs to the VM implementation
session. Await its new commit before resuming; do not repair or deploy stale source.
No new scoped validation or application/database recovery claim has been made.
Resume review of source 035b49e: SQL-auth fallback avoids Graph permissions,
and the PowerShell SQL/web/smoke scripts parse successfully. However, the
loyalty SQL and web VMs share one UAMI, which receives Key Vault Secrets
Officer over the entire existing retail vault; web is not read-only as claimed.
The web bootstrap also still exits zero when its application package download
fails. Coordinator reconfirmed the hold and assigned identity separation,
secret-scoped access and explicit failure handling to the implementation session.
Read-only Sweden Central quota check: regional cores 2/100 used and DSv5
family 0/100 used. This is quota evidence, not SKU capacity or policy approval.
No Azure mutation occurred during the resume review.
Source 641fffd separates loyalty SQL/web identities, but its Key Vault secret
role conditions remain a documented-support blocker. Readback confirms the
actual retail vault `nsretailb8fa09-vault` has RBAC authorization enabled and
public network access disabled. That does not establish support for the proposed
`@Resource[Microsoft.KeyVault/vaults/secrets:name]` condition: Microsoft's current
[ABAC overview](https://learn.microsoft.com/en-us/azure/role-based-access-control/conditions-overview)
and [condition actions](https://learn.microsoft.com/en-us/azure/role-based-access-control/conditions-format#actions)
document blob/queue data actions, not Key Vault secret data actions/attributes.
Stopped before any role assignment or apply; no live rejection or negative 403
test is claimed. Reported the need for a supported secret-scoped bootstrap or
approved isolated-vault boundary to the coordinator. No resources were restarted,
so no new pause or temporary-access cleanup is needed. Deployment, smoke tests
and a usable Firefox endpoint remain pending.
Source c4a028d replaces unsupported ABAC with three dedicated private,
RBAC-authorized workload vaults and separate writer/reader UAMIs. The existing
retail vault is untouched. Approved source merged cleanly, preserving Foundry
partial-deployment and pause evidence. Terraform formatting and validation pass;
all 28 offline mock plans pass, including the three VM gate/configuration tests.
These do not establish runtime bootstrap, negative 403 or application readiness.

Fresh live preflight is blocked before mutation: Azure CLI, PowerShell
Invoke-RestMethod and curl requests to ARM fail during TLS handshake with
ConnectionResetError 10054 / curl error 35. A final narrow subscription GET
through `az rest` fails identically. TCP 443 connectivity succeeds; cached account
metadata and token acquisition succeed, so this is not an observed authentication
denial or DNS SOA 403. No TLS-verification bypass or network-policy workaround used.
Runner power, current policy/image availability and state-based saved plan remain
unverified. No runner start, role assignment, deployment or state write occurred;
no temporary grant exists from this attempt and no compute needs re-pausing.
The coordinator received this exact blocker. Resume only after authenticated ARM
reads work, then complete fresh validation and review a primary-only saved plan
before apply. No DR standby, ASR, DR peering or orders publisher is authorized.

ARM connectivity restored on 2026-11-30. Verified runner initially deallocated
and workload VM list empty. All three approved marketplace images exist in
Sweden Central; D2s_v5 and D4s_v5 show no SKU restrictions. Inherited governance
assignments include MCAPSGovDeployPolicies and MCAPSGovDenyPolicies, unchanged.
Started only the private runner and transferred reviewed source with a verified
archive hash, without overwriting persisted runtime tfvars. Granted temporary
Reader at the workload/runner RGs and Storage Blob Data Reader at the exact
tfstate container. No deployment-write or secret permissions were granted.

Fresh primary-only, state-refreshed `terraform plan -lock=false` fails at
`infra/vm_workloads.tf:652`: truncating the deployment name to 15 characters
produces `nsretailb8fa09-`, and Windows computer names cannot end in a dash.
The preliminary 60-create/zero-update/zero-destroy rendering is NOT a successful
saved plan or apply approval. No Foundry SOA 403 occurred in this attempt.
Reported the need to preserve a unique role suffix within the Windows name
limit; did not modify the approved source independently.

Cleanup verified: removed all three exact temporary assignments; runner has
zero assignments in both subscriptions. Removed the newly generated, unused
VM SSH private/public key and cleared runner CLI account state. Runner is again
`PowerState/deallocated`; workload VM list remains empty. No other retail compute
was restarted, no VM was created and no Terraform state was written. Smoke tests,
negative 403 probes and usable Firefox endpoints await a corrected successful plan.

Source 32a6b51 fixes Windows names and adds actual-prefix regression cases.
Five targeted VM mock plans pass; the loyalty Release build succeeds using
the approved NuGet feed. A fresh read-only live plan now succeeds: 87 primary
creates, no updates or destroys, no DR/ASR/peering or Foundry changes. This is
infrastructure planning evidence, not application readiness. Bootstrap requires
publishing the WMS image and loyalty zip before starting app provisioning;
use separately reviewed saved prerequisite and remaining-create plans.

### VM validation checklist: all validation checks must pass
- Terraform/CLI installed, authenticated runner identity and exact subscription.
- Backend init, recursive formatting, validate, primary-only saved live plan
  and read-only state listing; no state write during preflight.
- Resolve template variables and validate JSON runtime inputs.
- Build loyalty (.NET 8) and WMS (Python 3.12, approved PyPI feed); no Node app
  is introduced or changed by this deployment.
- Static RBAC: separate SQL/web and WMS app/DB UAMIs, dedicated vault writers
  versus readers, exact ACR/package/queue data access and VM admin group.
- Preserve inherited governance, actual image/SKU/quota checks and public-disabled
  serving endpoints; no policy exceptions, Graph grants or auth.py changes.

### Section 7: Validation proof (primary VM source 32a6b51)

Private runner Terraform 1.17.2: recipe preflight passes installed tools,
authentication/subscription, init, recursive fmt, validate, primary-only plan,
state listing and template-variable scan. `main.tfvars.json` is not used;
persisted runtime and separate primary override JSON both parse successfully.
Fresh saved read-only plan SHA256:
`98158e0e18ed421a1084cf55586fafc7131ea44b59e4ffbdc06e72c480552075`.
All 87 changes are primary VM-tier creates; no existing resources are updated
or destroyed and no DR, ASR, peering or Foundry resource is changed.

Local loyalty `dotnet publish -c Release` passes. Private runner WMS Docker
build and non-root `import app` pass using Python 3.12 and the approved feed;
image ID `sha256:f6490fd6a84fa90dfdf7fe8a5d96684f60742624736a6203863a22fea4e509aa`.
The transfer initially used restrictive source permissions; corrected those
nonsecret tracked-source modes before rebuilding. No application source change.
Five VM mock cases pass, including both actual deployment-name prefixes.
No Node runtime is introduced or changed.

Static role verification: loyalty SQL writer is distinct from web reader,
WMS DB writer is distinct from app reader, vault assignments are restricted to
three dedicated workload vaults. Web has queue receiver and package blob reader;
WMS app has AcrPull and app-vault reader; only the existing admin group receives
VM admin login. Retail vault and authentication module are unchanged. Runtime
positive/negative authorization tests remain required after deployment.
D2s_v5/D4s_v5 are not in the inherited VM SKU deny arrays; actual images/SKU
readbacks and 12-core quota fit were verified. Governance assignments are intact.

### First package-stage execution and authorized narrow retry

Reviewed saved prerequisite plan: only package storage account, blob container
and private endpoint are created (3 creates, no updates/destroys), SHA256
`dc22d428943c243040060fb73570346bdf1be6f4c6681b50a18e50b2ae9ca285`.
The first apply failed at the initial Storage Account write with
`AuthorizationFailed` 403 for the runner principal. The live assignment was
at the exact same workload RG and the temporary custom role contained
`Microsoft.Storage/storageAccounts/write`; no broad roles or key permissions.
RBAC propagation/effective authorization remains unproven. Storage account
readback excludes `nsretailb8fa09vmpkg`; Terraform state lists no VM-tier instances.
No VMs, package container/private endpoint or application were created.

Coordinator authorized one retry only after cleanup, using the same narrow
scope/actions, a propagation wait up to ten minutes and fresh managed-identity
credentials. Scope/assignment must be checked against the saved plan. No
Contributor-style or subscription-wide write access is approved. A second
failure requires exact effective-role evidence, grant removal and runner pause.

### Retained package stage and current VM boundary

After full cleanup and ten minutes of propagation, fresh managed-identity login
and a regenerated three-create plan, Storage Account write succeeded. The account
and container were retained when private endpoint creation failed with
`LinkedAuthorizationFailed`: missing
`Microsoft.Storage/storageAccounts/PrivateEndpointConnectionsApproval/action`.
The coordinator approved exactly that additional management action, no data
actions/keys/role-assignment write. The subnet, blob zone and vaultcore zone all
belong to the workload RG; no additional or cross-RG grant was needed.

A fresh remaining-create plan contained only the package private endpoint,
SHA256 `8d4a0c1c642b4aae6ab4f7d2eef4b3055a85c65d3b3657df8779a47e362d8c44`.
That separately approved retry succeeded. Readback proves the connection is
Approved and endpoint provisioning Succeeded. Exactly three instances are in
Terraform state: `azurerm_storage_account.vm_pkg[0]`,
`azurerm_storage_container.vm_pkg[0]`, `azurerm_private_endpoint.vm_pkg[0]`.
Storage public network access and shared keys are disabled, anonymous blob
access is disabled, and minimum TLS is 1.2. No package has been published.

**New mandatory pre-VM prerequisite:** source 32a6b51 sets both Windows/Linux
VM identities to UserAssigned only, yet installs the Entra login extensions.
[Microsoft's Windows authentication requirements](https://learn.microsoft.com/en-us/entra/identity/devices/howto-vm-sign-in-azure-ad-windows#authentication-requirements)
require a system-assigned identity before the login extension. AMA also needs
its intended identity explicitly configured or the system identity available.
The proposed coupled repair is adding the required system identity while
preserving per-role UAMIs and selecting those UAMIs explicitly in WMS DB/standby
IMDS token requests. Those requests currently omit client_id; adding a system
identity without fixing token selection would break vault authorization.
Reported this source boundary to the coordinator; no VM or extension was created.
The earlier syntax/plan proof remains historical, not complete runtime readiness
or approval to bypass the newly identified prerequisite.

Final cleanup for this attempt is verified: all five temporary assignments
removed, zero runner role assignments in both subscriptions, and temporary
custom definition `<GUID>` absent. Its final effective
permissions were the 12 package-only storage/network management actions plus
the one explicitly approved storage PE approval action; no data/secret/key or
role-assignment permissions. Runner CLI account state and unused generated
VM SSH key were cleaned; runner is again PowerState/deallocated.
Workload VM inventory is empty and other retail compute was not restarted.
The package storage/private endpoint still bill; four-VM running estimate of
approximately USD605/month remains an approved estimate, not deployed capacity.
There is no usable loyalty/WMS Firefox endpoint yet; smoke/negative-403 and
private browser access verification remain pending corrected VM provisioning.

### Whole-apply preflight: source 3faca4e

The approved source now includes system plus per-role user identities, explicit
WMS DB/standby token client IDs, explicit AMA identity settings and the live-tested
Windows bootstrap fixes. Terraform fmt/validate and five VM tests pass.
SQL/web/smoke/bootstrap-check PowerShell scripts parse. No new live plan/apply,
runner restart or grant occurred in this resume; runner remains deallocated,
runner assignments remain empty and the existing package PE is Approved.

All outstanding prerequisites were reported together:

1. `Microsoft.RecoveryServices` and `Microsoft.SqlVirtualMachine` are
   **NotRegistered** in the Terraform subscription. Compute, Network, Storage,
   KeyVault, ManagedIdentity, Insights and ServiceBus are Registered. AzureRM
   has `resource_provider_registrations = "none"`; operator registration of both
   missing providers is required before the backup/SQL VM resources can deploy.
2. The whole VM apply creates runtime/admin role assignments, but prior temporary
   executor permissions excluded role-assignment write. Before proceeding, confirm
   either operator-created exact assignments plus matching Terraform imports,
   or an explicitly approved role-ID/principal-bound IAM assignment boundary.
   Do not infer unrestricted runner IAM permission from deployment approval.
3. `check-bootstrap.ps1` ignores Azure CLI exit status and skips absent JSON.
   Both required bootstrap commands must instead fail closed on a missing command,
   failed read or invalid instanceView, with an explicit subscription selection.
   Otherwise a successful script exit would not prove bootstrap readiness.
4. Stage network/vault private endpoints, per-role identities and runtime RBAC,
   then publish the image/zip before VM first boot. WMS exchanges its ACR token
   immediately with no RBAC retry, and cloud-init does not depend on the role
   assignments; a single parallel full apply would not establish that ordering.

Current quota readback is regional cores 2/100 and DSv5 family 0/100; this is
quota evidence, not reserved capacity. No additional cleanup is necessary from
this read-only resume. Smoke/negative-403/bootstrap instanceView checks and
private Firefox access remain unexecuted because no workload VM exists.

### Approved staged execution: source 31c7567

Operator registration of Microsoft.RecoveryServices and Microsoft.SqlVirtualMachine
completed; both return Registered in Terraform subscription <HUB_SUBSCRIPTION_ID>.
The coordinator approved operator creation of the exact planned runtime/admin
assignments followed by Terraform imports. The runner receives no IAM-write or
ABAC delegation. Permanent design roles must remain during temporary-access cleanup.
Provision identities, private vaults/endpoints and network prerequisites first,
publish the private image/zip and establish runtime RBAC before provisioning VMs.

Source 31c7567 requires explicit subscription and fails bootstrap checks on CLI
errors, missing/unparseable JSON or non-Succeeded/nonzero command results.
WMS ACR exchange now retries every approximately 15 seconds for up to 20 minutes.
Local Terraform fmt/validate and all five VM tests pass; all four PowerShell
scripts parse. Fresh scoped live validation and saved stage plans are required
before further apply. No workload VM, new temporary grant, image publication
or smoke-test result is claimed by these source/provider checks.

### All validation checks pass: current primary VM scope

- [x] Terraform and Azure CLI installed; managed-identity login and subscription pinned.
- [x] Private backend init, fmt, validate, scoped create-only plan and state list.
- [x] Template-variable scan and variable-file JSON syntax.
- [x] Policy, quota, images and private-only network review.
- [x] Loyalty/WMS build compatibility; Node.js runtime check (not a Node.js tier).
- [x] Static role-to-principal/resource review; no runner IAM-write permission.
- [x] Record current-source evidence, resolve errors, then validate through the skill.

### Section 7: Validation Proof - source 31c7567

Recorded 2026-11-30, current-source checks completed before 11:54:56 UTC.
Local Terraform fmt/validate and five focused VM mock tests passed after merging
31c7567. The SQL, web, smoke and bootstrap guard PowerShell scripts parse.
All 72 exact actions in the proposed temporary executor role match Azure's
provider operation catalogues; no DataActions, secret/key actions or IAM writes.
The mandatory private-runner Terraform recipe preflight passed installed tools,
subscription/authentication, init/fmt/validate/plan/state and template checks.
`main.tfvars.json` is absent (recipe SKIP); both actual runtime JSON files parsed.
Fresh current-state primary plan contains 84 creates and no updates/destroys,
non-VM-source changes, standby, ASR, DR peering or Foundry changes. Saved plan
SHA256: `99276043836b1fed1f71f6068813fe09f34fe37e591c46fca7209225777e25bb`.
This full review plan is not the staged apply artifact.

The .NET 8 loyalty Release build and Python 3.12 non-root WMS import passed
on the private runner using the approved NuGet/PyPI feeds. ZIP packaging initially
rejected epoch-dated transferred files; the standard ZIP timestamp-clamping option
resolved packaging and the build was re-run. Loyalty package SHA256:
`98c757ac991dff53d851316c725bdbfbd2d168f937208a8249ddce5796a5ab36`.
WMS image ID: `sha256:f6490fd6a84fa90dfdf7fe8a5d96684f60742624736a6203863a22fea4e509aa`.
No app publication or guest runtime result is claimed yet.

Static role review: four per-role UAMIs use dedicated private vaults, with SQL/PG
writers separate from app readers. Loyalty has Blob Data Reader and Service Bus
Data Receiver; WMS app has AcrPull. The admin group gets VM Administrator Login
only on the four new VMs. System identities support Entra login; AMA explicitly
selects the attached UAMI. Eight runtime and four VM admin assignments are planned;
the operator will create exactly these and Terraform will import them. No shared
retail vault role, tenant Graph grant, runner IAM-write or ABAC boundary is added.
Policy/quota/image review from the immediately preceding whole-apply preflight
remains applicable: source 31c7567 changes only bootstrap validation/retry scripts.
The fail-closed guard was additionally exercised with mocked CLI errors, missing
and malformed JSON, absent instanceView, failed guest execution, missing exitCode,
and a genuine success shape; all seven cases and subscription-pinning checks pass.

Prerequisite saved plan reviewed independently: exactly 47 creates, no updates or
deletes, no VM compute, role assignments, DR/ASR, Foundry or serving-resource changes.
It preserves the three package resources already in state. SHA256:
`86248ee012f0c9f2e4eb3d7a189893a392147ce36734d4bca9d10dee3ddf09f0`.
Apply must wait for the approved 600-second temporary-role propagation gate.

### Prerequisite apply stopped; cleanup verified

The reviewed 47-create plan was applied once after the 600-second wait, effective
assignment readback and a fresh managed-identity login. Twelve resources failed.
No retry, permission widening, policy deviation or resource deletion followed.
The Windows DCR failed with `LinkedAuthorizationFailed`, specifically requiring
`Microsoft.OperationalInsights/workspaces/sharedKeys/action` on the existing
`nsretailb8fa09-logs` workspace. This key-returning action was not granted.
Eleven other failures returned `AuthorizationFailed` for seven write actions
already present in the effective 72-action custom role.

Fourteen VM-tier instances remain in Terraform state: the three prior package
instances plus three NSGs, one subnet, two UAMIs, one dedicated vault, NAT gateway,
backup vault, Service Bus queue and the sensitive random administrator password.
The password remains in private state and is not reproduced here. No instance is
tainted. ARM lists no workload VMs; no runtime/admin assignment, application
publication, SQL/PG bootstrap, smoke/negative-403 probe or Firefox endpoint exists.
Keep all partial resources/state; cleanup removed only temporary access and the
unused guest SSH key/login cache.

All seven temporary assignments were removed. Runner assignments were verified
empty in both subscriptions. Custom role `<GUID>`
was deleted and verified absent; `retail-runner` is `PowerState/deallocated`.
Existing serving compute was not started by this VM attempt. The full primary
running estimate remains approximately USD605/month, not an incurred-cost claim.
Retained NAT, package endpoint and storage can still incur non-VM charges.

### Read-only authorization scope diagnosis

The actual temporary assignment was on:

`/subscriptions/<HUB_SUBSCRIPTION_ID>/resourceGroups/nsretailb8fa09-private-rg`

Its principal was `<GUID>`, matching the failed requests,
and its definition ID was:

`/subscriptions/<HUB_SUBSCRIPTION_ID>/providers/Microsoft.Authorization/roleDefinitions/<GUID>`

Each exact denied target ID is the assignment scope above plus `/providers/`
and the following suffix. Subnet paths use the actual existing retail VNet;
they are not in a separate shared-network RG.

| Failed Terraform address | Exact denied resource-ID suffix | Inside assignment scope |
| --- | --- | --- |
| `azurerm_public_ip.vm_nat["primary"]` | `Microsoft.Network/publicIPAddresses/nsretailb8fa09-vm-nat-primary` | Yes |
| `azurerm_network_security_group.vm["wms-app"]` | `Microsoft.Network/networkSecurityGroups/nsretailb8fa09-wms-app-nsg` | Yes |
| `azurerm_subnet.vm["loyalty-web"]` | `Microsoft.Network/virtualNetworks/nsretailb8fa09-vnet/subnets/vm-loyalty-web` | Yes |
| `azurerm_subnet.vm["loyalty-sql"]` | `Microsoft.Network/virtualNetworks/nsretailb8fa09-vnet/subnets/vm-loyalty-sql` | Yes |
| `azurerm_subnet.vm["wms-db"]` | `Microsoft.Network/virtualNetworks/nsretailb8fa09-vnet/subnets/vm-wms-db` | Yes |
| `azurerm_user_assigned_identity.vm_loyalty[0]` | `Microsoft.ManagedIdentity/userAssignedIdentities/nsretailb8fa09-loyalty` | Yes |
| `azurerm_user_assigned_identity.vm_wms_app[0]` | `Microsoft.ManagedIdentity/userAssignedIdentities/nsretailb8fa09-wms-app` | Yes |
| `azurerm_key_vault.vm["loyalty"]` | `Microsoft.KeyVault/vaults/nsretailb8fa09-lykv` | Yes |
| `azurerm_key_vault.vm["wms"]` | `Microsoft.KeyVault/vaults/nsretailb8fa09-wmskv` | Yes |
| `azurerm_monitor_data_collection_rule.vm_windows[0]` | `Microsoft.Insights/dataCollectionRules/nsretailb8fa09-vm-windows-dcr` | Yes |
| `azurerm_monitor_data_collection_rule.vm_linux[0]` | `Microsoft.Insights/dataCollectionRules/nsretailb8fa09-vm-linux-dcr` | Yes |
| `azurerm_backup_policy_vm.daily[0]` | `Microsoft.RecoveryServices/vaults/nsretailb8fa09-vm-rsv/backupPolicies/daily-14d` | Yes |
| Windows DCR linked workspace | `Microsoft.OperationalInsights/workspaces/nsretailb8fa09-logs` | Yes |

The seven declared write actions were verified in the live role definition before
deletion. Other NSGs, UAMIs and a vault succeeded with the same actions in the same
RG. Thus an additional-RG grant is not supported by the evidence and would not fix
these denials. Workload-RG deny-assignment readback was empty; subscription-visible
denies were confined to unrelated managed-resource scopes. Relevant failed-request
activity events were unavailable in the time-bounded query; unrelated events were
not used as evidence. The seven-action authorization root cause remains unproven.
Propagation/enforcement caching is a hypothesis, not an established diagnosis.
The managed-identity 24-hour group/app-role cache described in Microsoft Learn is
not proof for these direct RG role assignments.

<details>
<summary>Effective temporary management role before verified deletion (audit JSON)</summary>

```json
{
  "id": "/subscriptions/<HUB_SUBSCRIPTION_ID>/providers/Microsoft.Authorization/roleDefinitions/<GUID>",
  "roleName": "retail-vm-temporary-deployer",
  "assignableScopes": ["/subscriptions/<HUB_SUBSCRIPTION_ID>/resourceGroups/nsretailb8fa09-private-rg"],
  "permissions": [{
    "actions": [
      "Microsoft.Compute/virtualMachines/read",
      "Microsoft.Compute/virtualMachines/write",
      "Microsoft.Compute/virtualMachines/extensions/read",
      "Microsoft.Compute/virtualMachines/extensions/write",
      "Microsoft.Compute/virtualMachines/runCommands/read",
      "Microsoft.Compute/virtualMachines/runCommands/write",
      "Microsoft.Compute/disks/read",
      "Microsoft.Compute/disks/write",
      "Microsoft.ManagedIdentity/userAssignedIdentities/read",
      "Microsoft.ManagedIdentity/userAssignedIdentities/write",
      "Microsoft.ManagedIdentity/userAssignedIdentities/assign/action",
      "Microsoft.Network/virtualNetworks/read",
      "Microsoft.Network/virtualNetworks/subnets/read",
      "Microsoft.Network/virtualNetworks/subnets/write",
      "Microsoft.Network/virtualNetworks/subnets/join/action",
      "Microsoft.Network/networkSecurityGroups/read",
      "Microsoft.Network/networkSecurityGroups/write",
      "Microsoft.Network/networkSecurityGroups/join/action",
      "Microsoft.Network/networkInterfaces/read",
      "Microsoft.Network/networkInterfaces/write",
      "Microsoft.Network/networkInterfaces/join/action",
      "Microsoft.Network/publicIPAddresses/read",
      "Microsoft.Network/publicIPAddresses/write",
      "Microsoft.Network/publicIPAddresses/join/action",
      "Microsoft.Network/natGateways/read",
      "Microsoft.Network/natGateways/write",
      "Microsoft.Network/natGateways/join/action",
      "Microsoft.Network/loadBalancers/read",
      "Microsoft.Network/loadBalancers/write",
      "Microsoft.Network/loadBalancers/backendAddressPools/read",
      "Microsoft.Network/loadBalancers/backendAddressPools/write",
      "Microsoft.Network/loadBalancers/backendAddressPools/join/action",
      "Microsoft.Network/loadBalancers/probes/read",
      "Microsoft.Network/loadBalancers/loadBalancingRules/read",
      "Microsoft.Network/loadBalancers/frontendIPConfigurations/join/action",
      "Microsoft.Network/privateLinkServices/read",
      "Microsoft.Network/privateLinkServices/write",
      "Microsoft.Network/privateEndpoints/read",
      "Microsoft.Network/privateEndpoints/write",
      "Microsoft.Network/privateEndpoints/privateDnsZoneGroups/read",
      "Microsoft.Network/privateEndpoints/privateDnsZoneGroups/write",
      "Microsoft.Network/privateDnsZones/join/action",
      "Microsoft.KeyVault/vaults/read",
      "Microsoft.KeyVault/vaults/write",
      "Microsoft.KeyVault/vaults/PrivateEndpointConnectionsApproval/action",
      "Microsoft.Storage/storageAccounts/read",
      "Microsoft.Storage/storageAccounts/blobServices/read",
      "Microsoft.Storage/storageAccounts/blobServices/containers/read",
      "Microsoft.Storage/storageAccounts/queueServices/read",
      "Microsoft.Storage/storageAccounts/fileServices/read",
      "Microsoft.Storage/storageAccounts/PrivateEndpointConnectionsApproval/action",
      "Microsoft.ServiceBus/namespaces/queues/read",
      "Microsoft.ServiceBus/namespaces/queues/write",
      "Microsoft.Insights/dataCollectionRules/read",
      "Microsoft.Insights/dataCollectionRules/write",
      "Microsoft.Insights/dataCollectionRuleAssociations/read",
      "Microsoft.Insights/dataCollectionRuleAssociations/write",
      "Microsoft.RecoveryServices/vaults/read",
      "Microsoft.RecoveryServices/vaults/write",
      "Microsoft.RecoveryServices/vaults/backupconfig/read",
      "Microsoft.RecoveryServices/vaults/backupconfig/write",
      "Microsoft.RecoveryServices/vaults/backupstorageconfig/read",
      "Microsoft.RecoveryServices/vaults/backupstorageconfig/write",
      "Microsoft.RecoveryServices/vaults/backupPolicies/read",
      "Microsoft.RecoveryServices/vaults/backupPolicies/write",
      "Microsoft.RecoveryServices/vaults/backupFabrics/protectionContainers/read",
      "Microsoft.RecoveryServices/vaults/backupFabrics/protectionContainers/protectedItems/read",
      "Microsoft.RecoveryServices/vaults/backupFabrics/protectionContainers/protectedItems/write",
      "Microsoft.RecoveryServices/vaults/backupOperationResults/read",
      "Microsoft.RecoveryServices/vaults/backupOperations/read",
      "Microsoft.SqlVirtualMachine/sqlVirtualMachines/read",
      "Microsoft.SqlVirtualMachine/sqlVirtualMachines/write"
    ],
    "notActions": [],
    "dataActions": [],
    "notDataActions": []
  }]
}
```

</details>

### Narrow proposals requiring coordinator approval; no new grants

No additional RG or subscription-wide permission is proposed. Retain the same
workload-RG-only management boundary if a diagnostic retry is approved, and
reconcile every retained resource in a fresh remaining-create plan first. Do not
reuse the failed saved plan or silently replace/delete partial resources.

Preferred telemetry option: approve operator-side creation of exactly the Windows
and Linux DCRs above, using existing operator authorization, then import those two
exact Terraform addresses. Operator workspace permission readback includes `*`;
no workspace keys were fetched. This preserves the planned event/syslog/performance
collection without granting the runner any key-returning action.

A metrics-only AMA DCR targeting `azureMonitorMetrics` instead of Log Analytics is
a documented alternative. It removes the workspace destination but loses Windows
event/Syslog collection and requires explicit design/source approval and live
validation. Dropping only the Windows DCR would not resolve the Linux DCR's same
Log Analytics destination. Dropping both DCRs leaves AMA installed but does not
prove guest telemetry collection. Neither downgrade was implemented.

If runner-created Log Analytics DCRs are explicitly required, the single secret
permission exception would be `Microsoft.OperationalInsights/workspaces/sharedKeys/action`
only on:
`/subscriptions/<HUB_SUBSCRIPTION_ID>/resourceGroups/nsretailb8fa09-private-rg/providers/Microsoft.OperationalInsights/workspaces/nsretailb8fa09-logs`.
It returns keys and remains unapproved and ungranted.

Sources: [DCR performance-counter destinations](https://learn.microsoft.com/azure/azure-monitor/data-collection/data-collection-rule-samples#performance-counters),
[RBAC propagation troubleshooting](https://learn.microsoft.com/azure/role-based-access-control/troubleshooting#azure-role-assignments),
and [managed identity authorization limitations](https://learn.microsoft.com/entra/identity/managed-identities-azure-resources/managed-identity-best-practice-recommendations#limitation-of-using-managed-identities-for-authorization).

### Approved resume after authorization scope diagnosis

The coordinator approved operator creation of exactly the two planned Windows/Linux
DCRs, with their event/syslog destinations unchanged, followed by Terraform imports.
No runner sharedKeys permission or key retrieval is permitted. Recreate the same
72-action workload-RG-only role and previously approved narrow grants, wait 30 minutes,
then use a fresh MI login and a newly reviewed remaining-state prerequisite plan for
one retry. For an already-approved resource still denied, the operator may create
that exact planned resource and import it; no additional action or scope is approved.
Runtime/admin role assignments remain operator-created and imported. Continue
primary VMs, fail-closed subscription-pinned bootstrap checks, negative-403 smokes
and a documented private access path. Remove temporary access and deallocate compute
on completion or any new blocker. No failed saved plan may be reused.
Operator PUT/readback completed for both exact DCRs using API 2023-03-11;
both are Succeeded in Sweden Central, and their `law` destination is the existing
private workload Log Analytics workspace. No keys were retrieved. Their Terraform
imports are pending the 30-minute gate; runner remains deallocated during the wait.

### Thirty-minute gate completed; DCR import blocked before retry

Fresh role `<GUID>` and seven narrow assignments
were recreated without additional actions/scopes or sharedKeys permission.
The actual gate ran from 2026-11-30 12:26:30 UTC to 12:56:30 UTC. Only the
runner was subsequently started; its MI login was refreshed and the approved
Windows DCR CLI import was attempted.

Terraform's legacy `terraform import` failed while expanding unrelated resource
graphs, before recording any import. Both errors are `Invalid for_each argument`:
`azurerm_virtual_machine_data_disk_attachment.vm` uses the apply-time
`azurerm_managed_disk.vm_data` map, and
`azurerm_site_recovery_protection_container.asr` uses
`azurerm_site_recovery_fabric.asr`. These diagnostics do not indicate an ASR
deployment; DR/ASR flags remain false and no such resource was created.
The Linux DCR import was not attempted after the first failure.

Readback confirms the same 14 VM-tier state instances; neither DCR was imported.
Both operator-created DCRs remain Succeeded in ARM. No remaining-state prerequisite
retry, VM creation, runtime/admin role assignment, application publication or
smoke test occurred. The previously approved one prerequisite retry remains unused;
the seven-write-action authorization hypothesis was not retested.

As required for a new blocker, execution stopped. All seven fresh assignments and
the new custom role were removed and verified absent; zero runner roles were
verified in both subscriptions, the newly generated unused SSH key/login cache
was removed, and `retail-runner` is again `PowerState/deallocated`. No workload
resource, DCR or existing partial state was deleted.

Proposed next step, not executed: use Terraform configuration-driven `import`
blocks with a targeted, reviewed plan containing exactly the two DCR imports and
no resource creates, updates, replacements or deletes. This uses plan-time graph
evaluation instead of the failing legacy CLI import path and leaves the approved
workload source unchanged. If approved, remove the temporary import blocks after
state-only apply and regenerate the remaining-create prerequisite plan. The same
state-only import method may be needed for later operator-created runtime roles.

### Approved configuration-driven import method

Coordinator approved temporary import blocks for exactly the two DCRs, and later
for exact operator-created resources/roles. Each targeted saved plan must contain
exactly the expected imports and zero creates, updates, replacements or deletes;
apply only that state-only plan, then remove the temporary blocks.
The remaining-create prerequisite plan and one approved retry follow a recreated
72-action role, a new full 30-minute gate and fresh MI login.

The first import phase uses only workload-RG Reader (required to read DCR/workspace
metadata) plus Blob Data Contributor on the exact state container. No deployment
write role, ACR publication role or workspace-key permission is granted in this
phase. Both grants are temporary and will be removed on any blocker; the runner
remains deallocated during the initial state-access propagation wait.

## Current scope: approved Global Foundry execution and re-pause

Status: Validated.
Execution: Blocked after partial Foundry creation; no agent is operational.
User authorizes restart, Foundry-only deployment, managed Copilot prompt agent
tests, then pause again; GlobalStandard inference residency is accepted.
Target: Terraform <HUB_SUBSCRIPTION_ID>, existing retail RG/VNet, Sweden Central.
Recipe: Terraform saved scoped plan; existing managed-harness azd definition.
Candidate: GPT-5.1 2025-11-13 GlobalStandard10kTPM/NoAutoUpgrade, published
$1.25 input/$10 output per million billed tokens, test-sized usage only.
Steps: verify fresh quota/model/rates; narrow supported project custom role;
restart in dependency order; state-based Foundry-only plan with no other
resource update; azure-validate before apply; private/model/tools/tracing/
negative tests; persist results PR on current main; pause/clean temporary access.
Do not change auth.py, Graph/guest/policy/DR/fault controls. Private support
runtime remains gated until its harness-specific private proof succeeds.
All validation checks pass:
- Terraform scoped preflight: init/fmt/validate/plan/state, exact module target.
- Immutable saved plan: all21 changes are creates inside Foundry module only.
- RBAC: deterministic narrow runtime role; temporary deployment grant has
  role-ID ABAC allowlist only runtime/OpenAIUser; no serving-resource writes.
- Model: GlobalStandard GPT-5.1 version2025-11-13 quota0/1000 units confirmed;
  published prices verified, user accepts global residency.
- No Node runtime service is deployed by this stage.
Outcome: account/model and eight supporting resource instances retained;
private endpoint/project/DNS links/agent uncreated. Exact governance account
diagnostic was operator-created, verified and imported without runner key access.
SOA-read authorization fails in AzureRM despite successful same-MI CLI reads;
bounded approved read-only correction failed. Three verified DNS zones were
untainted through the separately approved state-only repair; no replacement
or refresh-bypass apply. Support remains disabled. Temporary access removed.
Final retail re-pause verified2026-11-28T16:33:47Z: all scoped stoppable
apps/AKS/databases stopped, managed nodes zero, runner deallocated and baseline
system identity restored. SQL S0 remains Online. See foundry-execution.md.

### Section 7: Validation Proof (Global Foundry infrastructure)

2026-11-28: Terraform1.17.2 private runner, locked AzureRM4.81.0.
Bundled azure-validate Terraform preflight executed with explicit
TF_CLI_ARGS_plan=-target=module.foundry_infrastructure: tools/auth/subscription/
init/fmt/validate/plan/state/template checks allPASS; main.tfvarsJSON not
applicable (existing valid private.auto.tfvarsJSON). Native25 mock plans PASS.
Saved live state-refreshed plan /opt/retail/foundry.tfplan:
SHA2560824f06bdfbd5b34b702d91418b66a8adde3acd7f80caa486930d5b61dc57854.
All21 changed resources are create-only inside module.foundry_infrastructure;
no serving-resource update/deletion. Validated module parameters pin
GlobalStandard GPT-5.1 2025-11-13, capacity10, NoAutoUpgrade.
Runtime role only agents/read, endpoint interaction, responses/read-write-delete;
temporary deployment role ABAC grants only runtime/model roles, no serving
write/keys/secrets/Graph actions. Existing policy predicates/diagnostic target
unchanged. No Node runtime/code container is introduced by infrastructure.
Saved-plan proof is infrastructure-only, not completed private-harness testing.

## Current scope: disabled Foundry support-agent infrastructure

Status: Approved design and IaC preparation only.
User lifted the Foundry hold for pending work; coordinator directs Terraform
first, current main, disabled-by-default infrastructure. No apply, new billable
resources, or start/change of paused retail resources is authorized.
Target: existing Terraform subscription <HUB_SUBSCRIPTION_ID>, Sweden Central, private mode,
MCAPSGovDeployPolicies without deviation. No Graph grants/guest identities/
secrets/auth.py changes.
Plan: inspect current scaffolding/runtime contract, verify private Agent Service
networking/current schemas/model quota and scoped policy predicates, propose
costs, implement gated Terraform, validate and non-mutating plan, PR.
Apply decision remains separate: model/version/deployment SKU/capacity,
private dependency costs, supported agent network mode and execution contract
must be explicitly approved. Bicep mirrors after Terraform PR merge.
Prepared for review, not validated for deployment:
- Plan/costs/approval boundary: docs/foundry-infrastructure-plan.md.
- infra/foundry.tf and infra/modules/foundry add a separate default-disabled
  Basic BYOVNet account/project/model/PE/DNS/IAM/governance-diagnostics stage.
  Native locked AzureRM4.81.0 supports injection/new project; no AzAPI added.
- Scoped ARM inherited-policy definitions/parameters and Sweden Central model/
  quota read2026-11-28; governance workspace verified. No mutations.
- Terraform1.16.4: backend=false init with existing local provider cache,
  root validate passed;25 native offline provider-mocked plan cases passed
  (8Foundry/1root integration/16existing guards). No test apply, live-state
  refresh or ARM what-if.
- Retail compute remains paused; no new roles, runner start, support enablement,
  resource apply, agent publication, auth.py or storefront runtime change.
Live-state plan, exact regional model pricing, minimal project-role review,
policy-profile ownership and harness-private data-plane proof remain pending.

## Current scope: storefront session refresh

Status: Validated.
Validated by: azure-validate workflow through ResolveErrors with the recorded
implementation, exact-source build, independent image scan and scope/RBAC proof.
User approved client-only automatic EasyAuth token refresh and one retry after
API401, in both environments. Only web/app.js runtime behavior changes: call
/.auth/refresh, re-read /.auth/me id_token, retry failed API once; refresh or
retry failure must show "Session expired, sign in again." Server validation in
retail/auth.py is unchanged. Terraform leads, Bicep mirrors after PR merge.
Prepare focused tests, web-only static-layer build on the existing private runner,
fresh exact-image scan with existing same13 no-fix OS advisory allowance only,
review/apply narrow web-only change, verify legitimate flow, remove temporary
access, deallocate runner, document evidence and PR. No policy deviation.
Target: existing Terraform private Sweden Central workload. No new resources.
Recipe: AZCLI operator image maintenance, not an infrastructure deployment.
Coordinator approved an out-of-band PATCH of only web linuxFxVersion after
the fresh image gate. Persist that exact digest in existing Terraform runner
inputs/docs; record prior digest for rollback and prove no image-attribute
drift on the next targeted read-only Terraform plan. No resource provisioning.
Existing target/subscription selection remains approved; every CLI mutation
uses explicit <HUB_SUBSCRIPTION_ID> subscription or exact ARM URL. No AZD environment needed.
Source aligned to origin/main; nine Node tests and73 Python regressions pass.
Server auth.py, index/CSS, data, other service images/settings are unchanged.
Actual authsettingsV2 readback: token store enabled, existing login parameters
scope=openid profile offline_access, existing client secret setting bound;
no auth configuration changes requested or made. Official Learn reference:
https://learn.microsoft.com/azure/app-service/configure-authentication-oauth-tokens
Browser JS served by unchanged Python3.13 image; no Node runtime in container,
no dependency install or new IaC. Local Node is test tooling only.
Temporary registry-only AcrPush grant recorded; no DB/Graph/runner identity
attachment or state-write role is needed for the image PATCH.
Pending: image gate, validation workflow, image PATCH, deployed source/health/
legitimate service probes, Terraform input/read-only drift proof, cleanup/PR.
Expired user-session proof is explicitly reserved for the user's Firefox;
no tokens/cookies requested, forged, or placed in evidence.
All validation checks pass:
- [x] Core: CLI installed/authenticated, explicit existing ARM target readback,
  reviewed source compilation, Node9/Python73 regressions. Bicep build/validate/
  deployment what-if are not applicable to this single-property image PATCH;
  no infrastructure template is applied. Compare protected config before/after.
- [x] Docker: reviewed web-only static layer builds on immutable approved base;
  exact published digest, nonroot UID and reviewed app.js/index readback pass.
- [x] Policy: exact same13 no-fix OS allowance, zero CRITICAL/fixable HIGH/Python
  findings; same private target/identity/TLS/auth/scaling, no new resource/SKU.
Section 7: storefront session refresh validation proof (2026-11-28).
`node --check web/app.js`, `node --test tests/test_storefront.js`9 tests pass;
`python -m unittest discover -s tests -q`73 pass; release17 regressions pass.
Private Docker build verifies UID10001 and exact reviewed app.js/index.html.
Reviewed app.js LF SHA256:
`253e207921d5591962a59d9799debf48786edf8cbd8735393d6220ed65203e00`.
Fresh published digest
`sha256:27c2fbd2b215ad3485934a4e0b8f4bc7c4a6ec5c94cd7840e413d6c32da3dfcf`
build gate and independent dependency-complete storefront rescan pass:
13 unchanged no-fix OS advisories/53 matches, zero CRITICAL/fixable HIGH/Python.
Immutable base unchanged c75b58fd...; existing runtime web AcrPull verified.
Previous image for bounded rollback:
`sha256:6214b0f29dfab81b149b3c0ea6fe6e6b3af789b7d4a4bafd22f9396d44bfca84`.
Static role review retains web UAMI/registry AcrPull and all server auth;
temporary registry AcrPush is scoped to the one private ACR only.
Coordinator additionally approved temporary existing BFF UAMI attachment for
read-only internal business probes; no new RBAC/Graph/DB membership required.
Outcome (2026-11-28): only web config/web linuxFxVersion was PATCHed out of band
to the gated27c2fbd2... image. Before/after ARM comparisons verify every other
web config property, auth settings, app settings, network, identity and plan
unchanged. Existing Terraform runner private.auto.tfvars.json now records the
same web digest; every other input is unchanged.
Private web/Front Door health200; unauthenticated app.js/bootstrap/history/
refresh remain401. Actual BFF-audience managed-identity orders readiness and
24-row catalog read pass. History readiness, exact two original fixture
customers (3 owned rows each), empty customer and401/403 negative probes pass.
Direct deployed app.js and expired user-session refresh are not claimed:
web EasyAuth correctly requires customer authentication. Coordinator declined
write-capable Website Contributor solely for source inspection; user checks
source/expired-session behavior in Firefox.
Targeted Terraform plan with -lock=false/no apply/no state write attempted under
temporary read-only roles. It reached web refresh but failed403 on
Microsoft.Web/sites/config/list/action, which Reader intentionally lacks.
The fresh image no-drift plan remains unverified, despite matching ARM image
and persisted input. Terraform state outputs still record the previous image;
the next authorized normal apply can reconcile them. No unreviewed plan applied.
Temporary AcrPush, workload/runner Readers and exact tfstate-container Blob
Data Reader removed; zero runner roles verified in both subscriptions.
Temporary BFF attachment absent; original system identity preserved; runner
verified PowerState/deallocated. No DB/Graph/admin-group permissions changed.
PR carries the client fix, tests, exact image gate binding and this limitation;
Bicep rollout of the same source/image contract is pending PR merge.

## Current scope: user-owned archived demo seed

Status: Validated.
Validated by: azure-validate workflow through ResolveErrors, recorded live
read-only preflight and focused regressions for operator data maintenance.
User requested at least50 archived orders; coordinator directs60 deterministic,
idempotent demo history rows over approximately two years, owned by the same
customer context used by the user's existing authenticated checkout. Terraform
leads and Bicep mirrors the exact script/data contract. Preserve all250,000
original history records, live orders and queue state. No forged customer token.
Recipe: scoped operator data maintenance on existing private MySQL, not new IaC.
Target: existing <HUB_SUBSCRIPTION_ID> lab/Sweden Central; no new billable resources.
Prepare the shared seed and tests, obtain the customer binding from the exact
existing real order, use temporary runner DB-admin access, verify row ownership/
counts/content/idempotency, remove temporary access and deallocate the runner.
User confirmed60 stored rows and retained latest30 API/display cap; no serving
image/API/UI changes.
The shared seed uses60 fixed `DEMO-HIST-V1-<owner-hash>-NN` IDs; fixed UTC dates
2024-11-01 through2026-10-01, fulfilled/returned/refunded/cancelled statuses and
1900..49899 cents deterministic totals. Replay inserts nothing; any conflicting
owned namespace fails instead of overwriting. No changes to serving code/schema.
One temporary workload-RG Reader and the existing DB-admin group membership
were recorded; no state/Contributor/Graph/identity attachment grant is needed
for the seed. Private runner Running and SDK access verified.
All validation checks pass:
- [x] Python seed/dataset/cloud15 tests pass, including exact60 rows,2-year
  date spread, ownership, replay, conflict refusal, unchanged original row and
  no orders/outbox writes.
- [x] Live `seed-private-history.py --verify-only` passes exact ARM SQL/MySQL
  scope, private target, actual fulfilled checkout session binding, and original
 250,000-row logical checksum; performs no data mutation.
- [x] Unchanged approved Python3.13 immutable dependency image; no new package,
  serving image, Node runtime, IaC, permission policy, or billable resource.
- [x] Recorded temporary Reader/admin membership, bounded60-row inserts only.
Section 7: seed validation proof (2026-11-28): local
`python -m unittest tests.test_datasets tests.test_cloud -q`15 passed; private
runner `PRIVATE_OWNED_HISTORY_DEMO_SEED_PREFLIGHT_PASS` with60 expected rows,
original250k/hash041ad932...unchanged, source real checkout session_id, mutation=false.
Core infra build/validate/what-if and Docker rebuild are not applicable: no
Bicep/Terraform deployment or new image is requested. Instead the exact operator
script validates live target/owner/original-checksum with --verify-only. CLI
auth and explicit RG Sweden Central readback pass; private policy/Entra/TLS
remain unchanged from the approved runtime. No Node app runtime is involved.
Outcome: initial seed inserted60, total250000→250060; exact content verified and
replay inserted0. Original250k/hash041ad932...unchanged before/after. Shared
manifest `data/history-demo-seed-v1.json` SHA256
`b5bdfcf8da403b90e1192a7fdc7d75ca10ee33f39703ba14e0937285a67c335c`;
final manifest-backed live preflight and replay pass, same owned logical hash
`5f3717c79ae1ddd453e417b4b36fae7cff5fec894f7756517d907b10c5dd9ee8`.
Actual owner BFF API read200/exact latest30/55ms. Existing live order and SQL/
outbox/queue state unchanged; no token fabrication.
The initial and final-replay temporary Reader grants, DB-admin membership and
BFF attachment are removed and absence verified; runner system identity is
preserved and it is deallocated. A transient local DNS failure was retried,
with live absence/readback verification rather than assuming cleanup succeeded.
73 full Python tests pass. Parity/docs updated; PR closeout pending.
Recipe is AZCLI operator data maintenance; no Terraform apply/state permissions.

## Current preparation: private History API and MySQL

Preparation status: Approved; shared directory consent verified read-only.
MySQL and History were deployed only after version/cost confirmation and
validated exact no-delete plans. Business probes and access cleanup are complete.
Database-stage status: Validated (runtime activation excluded).
Validated by the completed azure-validate workflow for the exact MySQL-only plan.
Database-stage outcome: Applied; ARM verifies8.4 Ready, public access Disabled,
shared cross-sub identity accepted, Entra admin group configured, all three
authentication/TLS settings correct. Historical data readback250,000 rows,
logical SHA256 `041ad932311e6f91a55a69232963e2f98a908303fdac4bfab0b65ebc83171464`.
Runtime history principal has USAGE and SELECT on `history.history` only.
MySQL resolves CREATE AADUSER client IDs into stored object-ID bindings, verified
read-only; bootstrap now checks that stored binding when replayed.
History `created` uses DOUBLE to preserve epoch precision in MySQL and permit
manifest-exact readback. No historical data was sent through the queue.
History runtime activation status: Validated (explicit BFF-only authorization successor).
Validated by: completed azure-validate checks through ResolveErrors; proof below.
Initial activation was validated/applied; its first authenticated business probe was blocked
by EasyAuth authorization before Python. Unauthenticated paths returned401 with
WWW-Authenticate; the initial valid exact v2 BFF token received403 with
x-ms-middleware-request-id, including /.auth/me. Application logs do not show
the rejected /ready request. The initial policy had empty allowedApplications and an
empty allowedPrincipals object. Coordinator approved a narrow explicit policy:
allowedApplications=[existing BFF client ID], allowedPrincipals.identities=
[existing BFF object ID]. No new identity, app role, Graph or DB grant.
Successor was validated and applied; BFF readiness/history and all negative
probes now pass. The explicit policy resolved the initial middleware403.
Temporary BFF attachment removed; original runner identity preserved. All three
temporary ARM roles were removed and absence verified across both subscriptions;
temporary DB-admin group membership removed and verified absent. Runner
is verified deallocated; all serving tiers remain active. Current real order/
SQL/outbox/queue readback remains reconciled and unchanged. Final docs/PR closeout.
Full refresh was not executable with current temporary privileges because it
reads unrelated runner-network resources. No additional broad access granted.
Target the existing History App Service and its dependencies; reject any
non-read/no-op change except an in-place History App Service update. Other
settings/images/governance remain unchanged; full-refresh drift is not applied.
Recipe: Terraform; target <HUB_SUBSCRIPTION_ID> / Sweden Central, existing private workload.
Scope: activate the existing history App Service and deferred Entra-only MySQL,
load staged historical records without queue dispatch, verify ownership and
history reads, preserve serving image gates/Foundry-disabled/private boundaries.
Current-main alignment, source/runtime review, live regional capability/cost
evidence, cost approval and saved no-delete validation are complete.
The coordinator relayed user completion of the admin script and approved about
USD19/month per environment, conditional on confirming the engine version and
any extended-support charge before applying.
Selected MySQL 8.4 GA: Sweden Central Burstable capability explicitly lists
Standard_B1ms (1vCore/2GiB) for 8.4; locked AzureRM4.81.0 supports version8.4.
32GiB auto-grow storage, 7-day backups, no HA/geo-backup. No current8.4
extended-support charge;8.0 enters automatic paid Extended Support2027-02-01.
The coordinator has been informed of this identical-version contract.

Deployment phases:
1. Use the existing private runner and temporary Contributor on the workload RG,
   Storage Blob Data Contributor on the existing Terraform-state account, and
   Managed Identity Operator on the exact shared UAMI. Record assignment IDs;
   remove and verify only these temporary assignments after maintenance.
2. Target only the four MySQL Terraform resource families (server, database,
   Entra administrator, configurations) in a saved no-delete database-stage plan.
   Existing web/history/worker resources are not applied in this stage. Preserve
   actual serving runtime inputs, not the local infrastructure-only defaults.
3. Verify private networking/Entra/TLS and bootstrap/load historical schema/data
   through the private runner with temporary database access. Historical data
   never enters the queue. Runtime history principal receives table SELECT only.
4. Review a new no-delete runtime plan to enable existing history App Service
   only after data readiness; retain every other image, warm floor, v2 auth,
   governance-owned setting and Functions trigger phase. Exact-image scan gate
   remains unchanged. Verify API ownership and history business probes.
5. Remove temporary access, deallocate runner, update parity evidence and open
   current-main PR. Deployment browser checks are user Firefox only.

Database-stage all validation checks pass:
- [x] Terraform recipe preflight on runner: installed/authenticated/init/fmt/
  validate/saved plan/state access/template scan PASS with the required helper.
- [x] Build: Terraform8.4 source validation and16 mocked workload regressions pass;
  no package install, image change or Node application/runtime in this stage.
- [x] Roles: temporary workload Contributor, state Blob Data Contributor, and
  shared-UAMI Managed Identity Operator recorded locally; no Owner/Graph write grant.
- [x] Policy/private/cost/consent: verified scope, exact8.4/B1ms/32GiB/7day contract,
  Entra-only/TLS1.2 settings, shared identity, and exactly6 creates across4 MySQL
  families; no other mutation or deletion. Runtime apps excluded from apply.

### Section 7: Database-stage validation proof (2026-11-28)

- Required `validate-terraform.sh /opt/retail/infra <HUB_SUBSCRIPTION_ID>`
  ran with exact four MySQL targets. All non-skipped checks PASS; missing optional
  `main.tfvars.json` SKIP (actual preserved `private.auto.tfvars.json` parsed).
- Saved plan `/opt/retail/infra/tfplan`, JSON
  `/opt/retail/mysql-stage-plan.json`, SHA256
  `c0846ecb79fa641ae6d4479b275b7c7da0b4a1f57c1b1d3dd975b4b5656ff5f3`.
- Reviewed target changes: server, database, Entra administrator, `aad_auth_only`,
  `require_secure_transport`, `tls_version`, all create only. Exact shared UAMI
  and tenant checked; existing apps remain unapplied until schema/load readiness.
- Source bundle SHA256:
  `f148f13d062aef0f7afd3f3b2225ede96a59d23632682ec70439efeaa206e8af`.
- Local `terraform validate`, `terraform test`:16 passed. Existing approved
  immutable artifacts unchanged; managed MySQL creation has no app image build.
- Graph consent readback and official version lifecycle evidence recorded above.
  Standard8.4 support avoids8.0 extended-support billing. Cross-subscription UAMI
  acceptance was a creation gate and was subsequently verified.

### History activation validation

All validation checks pass (History-only scope):
- [x] Required Terraform recipe preflight: installed/authenticated/init/fmt/
  validate/plan/state-list/template scan PASS; optional main.tfvars.json SKIP.
- [x] Source build/regressions:16 focused Python tests pass; existing Terraform
  validation and16 mocked infrastructure tests pass. No image/package changes.
- [x] Private/policy scope: exactly one in-place update of the existing History
  App Service; no other writes, creates or deletes; shared MySQL8.4 contract,
  populated MYSQL_HOST/database, Entra admin, TLS settings and data readback pass.
- [x] Deployment roles are the recorded temporary least-scope grants; no new
  runner-network privilege or Owner/Graph permission is requested.
- [x] Runtime gate keeps exact immutable artifacts, private/keyless boundaries,
  Foundry disabled and all other components unchanged. Fresh scans run before apply.

Section 7 runtime proof: required preflight completed2026-11-28 on the private
runner with History App Service/configuration/admin targets; those dependencies
are no-op except the existing History App Service update. Plan SHA256
`1101c4398a121fe303258acb8669a66445a9d802b8b95295075231ac8cdfcd3a`.
`review-private-runtime-plan.py --enable-mysql-history` passed.
`python -m unittest tests.test_cloud tests.test_datasets
tests.test_release.PrivateHistoryPlanTests -q`:16 passed.
Python3.13 base container and Python3.12 Functions package are unchanged; no Node
app runtime/build stage is involved. Node26 is laptop tooling, not app runtime.
Official workflow completed through ResolveErrors with all scope checks passing.
Existing History UAMI registry AcrPull readback succeeds. Explicit target RG
readback is Sweden Central/<HUB_SUBSCRIPTION_ID>; no new role or Container Apps deployment.

Authorization successor Section 7 proof (2026-11-28): required recipe preflight
passes; exactly one History App Service update, all other dependencies no-op.
Saved-plan SHA256
`41144fb6d92f00cb3f543c944d9510b7536a5f4ec68e1efa281155e3909f9a79`.
Private/keyless/exact-image/BFF-only caller/data-readback reviewer PASS. Actual
local `terraform test`16 passed (the runner has no test files and its0-test
output is not validation evidence). Full Python repository71 tests passed.
Exact policy: allowedApplications=`<GUID>`;
allowedPrincipals.identities=`<GUID>`.
No authorization widening, role, Graph, DB or new-order mutation. Temporary web
UAMI attachment is coordinator-approved solely for read-only probes and must be
removed and verified after them.

### Shared directory-identity decision (2026-11-28)

- The user replaced the per-environment identity proposal with **one shared UAMI**
  in a standalone RG. The Bicep session owns its creation and prepares the single
  tenant-admin consent script. No Terraform-side duplicate identity/script.
- Both subscriptions are in tenant
  `<TENANT_ID>`. The coordinator-relayed ID is wired into
  `.local/release/private.infrastructure.tfvars.json` as
  `mysql_directory_identity_id`:
  `/subscriptions/<WORKLOAD_SUBSCRIPTION_ID>/resourceGroups/retail-shared-identity-rg/providers/Microsoft.ManagedIdentity/userAssignedIdentities/retail-mysql-directory`.
  ARM readback verifies principal `<GUID>`,
  client `<GUID>`, the exact tenant and Sweden Central.
- Cross-subscription assignment was unconfirmed during preparation, then accepted
  and verified by the scoped deployment. A future rejection remains a stop;
  do not create a duplicate or relax authentication.
- Exactly `User.Read.All`, `GroupMember.Read.All`, `Application.Read.All`
  application permissions; no Directory Readers or password-auth deviation.
  Graph readback at `2026-11-28T07:49:51Z` verifies exactly these three application
  roles for the shared principal; evidence:
  `.local/release/mysql-directory-consent.json`.
- Terraform's shared contract is Entra-only, `require_secure_transport=ON` and
  single-value `TLSv1.2`. TLS source formatting and Terraform validate passed.
- The previous separate-identity template was only built/validated/previewed,
  never deployed; it was removed after the user changed the plan. No agent made
  Graph grants or created the separate identity. Subsequent shared-identity
  deployment and temporary maintenance access are recorded above.
- Initial bootstrap kept `provision_mysql_history=false` until consent/validation.
  Current approved runtime inputs enable MySQL/history; Foundry stays disabled.

Historical release status: Validated (not authorization for the current MySQL scope)
Validated by: azure-validate workflow; reviewed private retail-runtime scope, with exact
lab finding dispositions below, not a clean scanner attestation.

**Current scope: approved web-only UI/auth-state release**, recipe Terraform.
The existing workload remains active. New web digest
`sha256:6214b0f29dfab81b149b3c0ea6fe6e6b3af789b7d4a4bafd22f9396d44bfca84`
is a static-file layer over the exact previously deployed image; no packages,
other role images, Functions ZIP, warm floors or auth trust change.
This successor also removes generated catalog fixture labels in the display
layer only; dataset values, API payloads, IDs and hashes remain unchanged.
The intermediate `852040e5...` digest was never applied. Existing
governance-owned SQL Express assessment and private Defender scanner access are
explicitly preserved; no policy bypass or public access is introduced.
The coordinator approved the same13 individually listed no-fix OS advisories
for this exact digest, conditional on a fresh identical-set scan with zero
CRITICAL/fixable HIGH/Python findings. Temporary registry AcrPush was removed.
Fresh no-delete plan and scan must pass before rollout.

**Previously executed scope: fulfillment activation after verified warm replicas**, recipe Terraform
`infra`. User selected private backends, respecting MCAPSGovDeployPolicies.
Validation scope: retail-runtime

**Customer-browser verification: Blocked** pending an existing account in the
selected tenant. No guest/Graph grants or tenant-auth relaxation were added.

The complete cloud baseline is captured. Approved warm min1/max2 replicas are
applied for payment/profile, and three real component payment round trips pass
at2792ms/1541ms/243ms. The final plan applied successfully through all baseline/
live-host/artifact gates and strict post-apply identity reconciliation. Both
triggers are now active. Five preselected fixture events passed real post-apply
publish/fulfillment/receipt/notification readback, with successful live consumer
traces. Post-activation payment also passes (last1598ms). Initial180k backlog
is draining;178,931 remained at the last read, Service Bus active0/dead-letter0.
Sweden Central retail API: idle vCPU and GiB seconds are bothUSD0.000003;
active vCPU secondsUSD0.000024. Two0.25-vCPU/0.5-GiB minima cost aboutUSD11.83
per730h entirely idle orUSD39.42 entirely active, before free grants/requests.
Executed activation plan and validation proof are below; earlier trigger-activation
plans were not applied.
The approved activation starts the fixture's180,000-event backlog and may take
at least25h to drain at10 events/5s. It does not certify fresh-order fulfillment.

- [x] Terraform recipe preflight on the private runner: CLI/authentication,
  init, formatting, validate, saved plan, state access and unresolved template scan.
- [x] Python regressions and digest-bound artifact scanner (latest63 tests;53 accepted
  OS HIGH matches, zero CRITICAL/Python HIGH, Functions zero HIGH/CRITICAL).
- [x] Actual runtime-plan private/keyless/Entra boundaries, no deletes, exact
  image/ZIP hashes, secret-scoped runtime RBAC and documented scanner dispositions.
- [x] AKS manifest validation and private TLS contract; no private key in Terraform.
- [x] Record new plan hash/proof; complete azure-validate before azure-deploy.

The approved release creates a temporary Vault Secrets Officer assignment for
the runner only while provisioning two named secrets, then removes it. OIDC
credentials expire after 30 days and are encrypted to a runner-only ephemeral
RSA key before crossing ARM; no plaintext credential in arguments, state or
logs. Runtime identities retain only their existing secret-specific reader grants.
Private Functions publication may add one sites/SCM private endpoint using the
existing private DNS zone (approximately $7.30/month plus traffic); no public
SCM access or publish passwords. MySQL remains deferred.

User-directed volume ingestion: stage the synthetic files in an Entra-only
private Blob container with manifest/hash verification, then load databases
from the in-VNet runner. Do not send database rows from the laptop. Inspect SQL
and PostgreSQL capacity first; no automatic size/SKU increase.

### Current execution record

**Latest evidence, 2026-11-27:** the private runtimes and Front Door route are
active. Web OIDC secret reference is Resolved and explicit login returns the
correct Entra302; anonymous root remains401 and browser sign-in is unverified.
Functions original deployment is SCM status4/complete/active; both correct
functions are indexed/disabled and a verified publication receipt is saved.
AKS workload-identity component checkout/payment/idempotency/decline/Cosmos
checks pass. SQL bootstrap was repaired to bind application client-ID SIDs,
not object IDs; exact broken legacy grants revoked, serving DDL still denied.
No Graph grant, identity trust expansion or image change was required.

The fixture was generated on the private runner, matched against the checked-in
manifest and round-tripped through private Blob with all file hashes/sizes
verified (1,212,123,721 bytes). SQL native pilot passed (2,000 rows,1.12s,
24,182,784 used bytes;4,627,628,032 conservative projected bytes vs
10,737,418,240 maximum). Three bounded CPU/RAM-limited load jobs were launched;
PG100,000 profiles and Cosmos10,000 products now match their hashes, SQL
related-table loading/readback is ongoing. Blob/Cosmos temporary ingestion
writers have been revoked and absence verified. Fulfillment remains gated:
180,000 pending fixture outbox events imply at least25h at the present
10-events/5s publication limit; no fresh-order fulfillment claim.

**Applied runtime publication repair (earlier403 diagnosis):** the reviewed runtime apply completed, AKS orders
is Running and its private ILB is assigned. Both ACA apps and the storefront
container exist; the exact edge managed private connection is Approved.
Functions private SCM resolves to10.40.10.16/Approved; it formerly returned403 while
the app itself was Disabled. The host now follows the application runtime
so private package publication can work, while independently setting both
`AzureWebJobs.publish_outbox.Disabled` and
`AzureWebJobs.fulfill_order.Disabled` to true until the separately reviewed
fulfillment activation. This does not start message/timer processing.
This repair was revalidated and applied through the saved-plan gate.

**New approved runtime phase, 2026-11-27:** user chose `accept_lab_risk` through
the coordinator. The 13 individual no-fix OS advisory dispositions are recorded
in `docs/deployment.md` and bound to the reviewed image digest. Raw findings
remain visible; any CRITICAL, fixable HIGH, Python finding or new/unlisted
advisory blocks release. Proceed with private secrets/OIDC, AKS/ACA/Functions,
edge activation, business probes and capacity-proven volume load. No Graph
tenant grant, MySQL password fallback, Foundry/model, policy exemption, DR or
fault execution is authorized. Revalidate each additive runtime plan before apply.

**Earlier infrastructure-only outcome, 2026-11-27:** final staged infrastructure apply emitted
`PRIVATE_INFRASTRUCTURE_APPLY_COMPLETE`. P0v3 shared plan, both disabled/private
apps, all ten explicit workload private endpoints, and the disabled Front Door
origin exist. Route remains intentionally absent until reviewed activation.
SQL/PostgreSQL bootstrap and replay emitted `PRIVATE_DATABASE_BOOTSTRAP_COMPLETE`;
effective serving DDL denial was verified for orders/payment/profile.
Six seed products are verified in SQL and Cosmos; no million-record Azure load
or synthetic purchase probe has run.

All five current image digests are
`sha256:c75b58fd75345061180d6187230d1c1ec5667c6a9884e2f1cb2d1d3330c82c87`.
The 53 HIGH/13-unique-advisory OS findings are individually accepted for this
exact private-lab image; the gate now passes with zero CRITICAL and no
HIGH/CRITICAL Python-package findings. Exact accepted exposure distinctions
are in `docs/deployment.md`. Functions ZIP hash is recorded in section7.

Temporary catalog collection-writer assignment
`<GUID>` was deleted and its absence verified.
Temporary registry AcrPush assignment
`<GUID>` was revoked and its absence verified.
Runtime AcrPull/catalog-reader roles remain. Runner deployment/admin privileges
remain pending completion of the application release; no tenant Graph grants.
SQL is Online/S0 with a configured 10GiB maximum; that maximum is not measured
million-order storage/ingestion headroom. Cloud volume load remains unverified.

**Latest user decision:** S1 web tier is authorized, one shared Linux plan
at $69.35/month (+$56.21 versus B1). Re-enable `provision_web_tier` using a
fresh no-delete plan; runtimes remain disabled during provisioning. If S1
fails specifically with placement capacity, coordinator approved P0v3 below
the S1 price. No other automatic SKU/region/policy substitution.

**Actual S1 result:** reviewed apply failed with 409 Conflict, extended code
03029, "No available instances." Its two existing-resource updates completed;
no application runtime was enabled. Proceeding with the coordinator-approved
P0v3 fallback at $64.97/month, $4.38 below S1, using another fresh no-delete
plan in the same resource group/Sweden Central. No region or policy change.

**P0v3 result:** plan and both private/disabled apps were created successfully,
as were their two private endpoints and the Front Door origin. The route
failed because the origin is Disabled. Infrastructure-only provisioning now
explicitly keeps the origin disabled and defers route creation until reviewed
runtime activation; no application is enabled just to satisfy the route API.
Front Door's separate managed private connection is Pending; direct runner
web/history private endpoint connections are Approved.

Runner bootstrap completed; managed identity Blob access through private IP
10.41.0.5 succeeded. Policy-owned `FirstPartyUsage=/Unprivileged` IP metadata
is retained. The follow-up runner apply added only its scoped Private DNS
Zone Contributor role: zero changes/deletions.

Previously applied backend plan was `/opt/retail/private.tfplan` on `retail-runner`:
SHA256 `d4b12e097cf95424f4ec1de2379edf3c6f2ffa087964bc723043fe5f36162e00`,
17 creates, one Storage retention update, 120 no-ops, no deletions/replacements.
Actual managed-identity remote state init, Terraform validation and plan
succeeded. Local schema validation and all 12 mocked plans passed after
the runner DNS fixes. The first retail apply partially provisioned 121 tracked instances, including
AKS/PostgreSQL/ACA/Cosmos/Redis/SQL/Bus. It then stopped with three errors:
B1 App Service capacity, empty private Bus Deny ACL unsupported by AzureRM,
and AzureRM Storage key-based data-plane polling.

Storage/Bus were verified Succeeded, public access Disabled, key/local auth
disabled; only their failed-create taints were cleared to retain these exact
resources without destruction. AzureRM 4.81's supported Storage feature
`data_plane_available=false` is now selected for private infrastructure
bootstrap; Blob retention remains ARM-managed. `storage_use_azuread=true`
prevents key-auth provisioning. This does not attest to data-plane readiness:
private DNS/PE/Entra probes remain required before release.
Private Bus uses the API-required empty ACL default Allow while public access
and trusted-service bypass remain disabled. Public Premium retains Deny/CIDRs.
All 14 Terraform mock tests pass after these repairs.

**Earlier direction, now superseded by the S1 selection above:** proceed
with available backends and present App Service options. No B1 retry or SKU
substitution was authorized then. `provision_web_tier=false` deferred the plan,
two apps, two endpoints and Front Door origin/route. Existing edge/WAF resources
are retained; the storefront output is null, not a pretend usable URL.
All 15 Terraform tests pass, including private-backend-only deferral.
The regional Web usage API reports 0/10 instances. B1 failed placement capacity;
B2/S1/P0v3 are regionally offered but real create capacity is unproven.

All application/container/fulfillment activation flags are false; MySQL and
Foundry remain deferred. Private Blob namespace conflicts are avoided by
adding the Functions record to the runner's existing state Blob zone.
The runner is linked to retail service DNS including ACA; AKS system-zone
runner connectivity still requires post-provisioning verification.

**Backend recovery apply completed, 2026-11-27:** explicit
`PRIVATE_INFRASTRUCTURE_APPLY_COMPLETE` marker received. Eight workload PEs
report Succeeded; Functions exists and is Disabled. Discovered AKS system
zone `<GUID>.privatelink.swedencentral.azmk8s.io`
was linked to the runner VNet; link reports Completed. This AKS-owned-zone
link is an operator-created post-provisioning resource, not root Terraform
state; retain it when updating the managed cluster.

Preferred ACR cloud build `dt1` failed in six seconds at registry login403:
its public-hosted agent cannot access this private registry. No public
exception was added. The approved existing private runner is building instead,
with a registry-scoped AcrPush assignment
`<GUID>`; now revoked after publication.
No private ACR dedicated agent-pool cost was added.

The shared host Azure CLI default subscription changed during other work.
Subsequent host commands explicitly pin the approved subscription; no global
default is changed back. A resource-group-not-found read was from that wrong
default, not loss of the deployed resources. Actual apply uses the runner's
fixed MSI subscription and the reviewed hash-bound plan.

Unsuppressed source scan before the local-user fix: 126 passed, 53 failed.
Current actual backend-only plan scan: **94 passed, 29 failed**, zero parsing
errors, Checkov 3.4.6. Earlier full-tier scans threw CKV_AZURE_13 exceptions for
the two App Service auth-v2 blocks; their authentication fields were verified
independently. Those apps are absent from the current backend plan. This is
NOT a clean scanner result or approval to activate code.
`scripts/review-private-plan.py` ran against the actual plan and verified
private networking, Entra-only SQL/PostgreSQL, keyless services, disabled
application runtimes, no MySQL/Foundry activation, and no deletion.

**S1 plan review, 2026-11-27:** the first fresh plan proposed seven creates,
three non-destructive updates and no deletes. One update would remove the
Azure/governance-configured AKS Defender profile. That plan is NOT approved
for apply. `infra/compute.tf` now preserves that specifically policy-managed
field; a fresh plan/hash is required. Scanner retained 119 passes/39 findings
and two CKV_AZURE_13 unsupported auth-v2 exceptions, independently checked
by actual-plan auth assertions. No suppressed checks.

**Artifact activation gate:** Functions ZIP has 49 verified pinned dependencies
and zero HIGH/CRITICAL findings. The first complete image scan found
HIGH/CRITICAL Debian 12 and Python-package vulnerabilities, so application
activation remains blocked. Supported Debian 13 ODBC packaging was verified
against Microsoft Learn; the refreshed image uses Trixie with OS updates,
fixed msgpack/urllib3/setuptools bounds and `pip check`. A new complete scan
and native-driver test must pass; an image rebuild alone is not clearance.

### Exact private-lab finding dispositions

Coordinator authorized documenting accepted lab risks, not blanket suppression.
Every raw finding remains in `/opt/retail/checkov.json`; boundary evidence is
`/opt/retail/boundary-review.log`. No Checkov skips were added.

| Checks | Disposition and remaining limitation |
| --- | --- |
| CKV_AZURE_140 | Scanner expects obsolete Cosmos `local_authentication_disabled`; current provider `local_authentication_enabled=false` verified in actual plan. |
| CKV2_AZURE_32, CKV2_AZURE_45, CKV2_AZURE_33 | Vault/SQL/Storage endpoint graph references are unknown before apply. Explicit endpoint configuration exists in `infra/network.tf`; post-apply private DNS/connectivity verification remains required. |
| CKV2_AZURE_57 | PostgreSQL uses delegated-subnet private VNet integration, not a private endpoint. Public access and password auth both disabled. |
| CKV2_AZURE_21 | Blob read/write/delete diagnostics configured on the Blob service in `infra/diagnostics.tf`; graph target ID unresolved before apply. Verify resulting diagnostic settings. |
| CKV_AZURE_170, CKV_AZURE_226, CKV_AZURE_232 | Accepted single-node Free AKS lab: no paid SLA/ephemeral disk/dedicated critical-only system pool. Not production HA; disk uses host encryption. |
| CKV_AZURE_116, CKV_AZURE_117, CKV_AZURE_172 | No Azure Policy add-on, disk CMK or CSI rotation. Inherited ARM governance remains enforced; host encryption enabled; application does not use CSI secret mounts. |
| CKV_AZURE_211, CKV_AZURE_212, CKV_AZURE_225 | Accepted small/non-zone-redundant lab plans, not multi-instance production HA. Applies to both plans, with Functions running separately on Flex. |
| CKV_AZURE_229, CKV_AZURE_233, CKV_AZURE_136, CKV_AZURE_206 | Accepted single-region SQL/ACR/PostgreSQL/Storage configuration; no zone/geo-replication claim or DR test authorization. |
| CKV_AZURE_224 | Synthetic orders do not require SQL Ledger/nonrepudiation. Ordinary transactional integrity and reconciliation remain required. |
| CKV_AZURE_100, CKV_AZURE_117, CKV_AZURE_199, CKV_AZURE_201, CKV2_AZURE_1 | Accepted platform-managed encryption instead of customer-managed keys/double encryption for synthetic lab data. No CMK lifecycle or key recovery claim. |
| CKV_AZURE_202 | Service Bus does not access a CMK, so no namespace identity is needed; runtime callers use Entra managed identities with queue-scoped roles. |
| CKV_AZURE_17 | No incoming client certificates: customer auth is Entra/OIDC, not mTLS. Apps remain private; auth-v2 require-authentication/HTTPS independently verified before activation. |
| CKV_AZURE_65, CKV_AZURE_66 | Detailed error messages and failed-request tracing intentionally disabled to avoid sensitive diagnostic output. Application Insights/http logs retained. Applies to both apps. |
| CKV_AZURE_88 | Stateless container services do not need Azure Files; business data remains in managed databases. Applies to both apps. |
| CKV_AZURE_36 | Storage trusted-services bypass intentionally disabled; private endpoint plus Entra identity is the access boundary. Do not enable broad bypass to satisfy the scanner. |
| CKV_AZURE_33 | Functions uses Blob/Table, not Azure Storage Queues; fulfillment queue is Service Bus. No unused Queue-service logging added. |
| CKV_AZURE_24 | SQL auditing routes to Log Analytics with accepted 30-day lab retention, not >90 days. No compliance-retention claim. |
| CKV2_AZURE_2 | SQL vulnerability-assessment storage integration deferred; lab database is private/Entra-only and contains synthetic schema/seed data. This is an accepted lab capability gap, not a passed database vulnerability scan. |
| CKV_AZURE_164, CKV_AZURE_166 | Registry signing/trust and quarantine policies are not configured. Private ACR, no anonymous/admin access, immutable digest pinning, temporary publisher-role removal and the individual artifact scan gate mitigate this accepted synthetic-lab supply-chain limitation. Only the exact approved image is released; raw findings remain visible and no image is claimed signed/quarantined. |

The local-user finding CKV_AZURE_244 was fixed, not accepted: Functions Storage
now explicitly disables local users, in addition to shared keys and anonymous
access. Effective service configuration and all endpoint relationships must
be verified after provisioning; a successful plan is not data-plane recovery.

### All validation checks pass (retail infrastructure)

- [x] Terraform/CLI installed and selected subscription authenticated.
- [x] Managed-identity remote backend initialization and state read.
- [x] Terraform format/schema validation and actual private saved plan.
- [x] JSON variables parsed; no unresolved template inputs.
- [x] All 15 focused private/public/activation/deferral mock plans pass.
- [x] No Node.js application runtime; Python 3.12 target build/import evidence
      recorded below. Infrastructure phase does not publish/run code.
- [x] Static role review: runtime roles scoped to target resources; database
      users still require independent data-plane creation. Runner Owner only
      on workload RG; no subscription Owner or tenant Graph grants.
- [x] Actual private-plan scan findings individually resolved or dispositioned.
- [x] Complete fresh backend-only validation workflow and proof before apply.

The staged web-tier route fix additionally requires an actual plan with no
route resource, a disabled origin and no destructive changes. Its validation
proof is recorded separately below; old backend evidence alone is insufficient.

Runner: no public IP/inbound ports, ARM Run Command administration; Ubuntu24.04
image24.04.202611170, one D2as_v5 (2vCPU/8GiB), 32GiB StandardSSD,
secure boot/vTPM, SSH passwords disabled. Egress-only NAT for package/ARM
access; private Blob endpoint/DNS for keyless state. Separate 10.41/16 VNet
will peer to workload10.40/16. Bootstrap state remains ignored/local until
private storage is reachable.
VM identity: Owner only on new lab workload RG, Network Contributor on runner
VNet, Blob Data Contributor on state account. Remove elevated deployment
role after release; no subscription Owner or tenant Graph grants.
Runner full-month allowance about $110-$125: compute67.16 + NAT32.85 +
IPv43.65 + disk/PE/DNS/traffic. Deallocate outside deployment/tests; disk/NAT/PE
still bill. Workload acknowledgment approximately $1400; runner is incremental.
MySQL history and Foundry/model remain deferred; no DR/fault actions.

### Private runner validation

- [x] D2as_v5 previously returned no regional restriction; current family quota100/usage0.
- [x] Ubuntu image24.04.202611170 exists in Sweden Central.
- [x] Terraform runner schema validation passes.
- [x] Saved plan, resource/security/cost review and validation workflow.

The state bootstrap was separately validated/applied successfully on
2026-11-27; its proof below does NOT validate the retail application scope.

Coordinator-delegated resumption: create lab-only Entra objects and state storage;
Previously public Sweden Central/Standard Bus; now explicitly superseded by the
user's private-backend decision and approximately $1400 workload acknowledgment.
No tenant-wide Graph grants, password fallback, fault/DR operations or
Foundry invocation. MySQL/history is explicitly deferred, not replaced.

Bootstrap list: new tagged resource group, one Standard_LRS StorageV2 account,
versioned private blob container and operator-scoped Blob Data Contributor role.
HTTPS/TLS1.2, encryption, no keys/anonymous blobs; firewall default deny with
the observed operator address only. No public unrestricted storage access.
State bytes/transactions expected under $5/month, not an account billing cap.
This phase does not create compute/databases or enable applications.

**State-only temporary lab exception (coordinator decision):** the shared
runner has destination-dependent corporate egress: fresh probes returned
<CLIENT_PUBLIC_IP> and <CLIENT_PUBLIC_IP>. Both explicit /32 attempts failed with
Storage403 AuthorizationFailure; token tenant/operator and Blob Data Contributor
were verified. The coordinator authorized temporarily allowing the state
account's public network while retaining keyless Entra/RBAC, no anonymous blobs,
TLS1.2, encryption/versioning/retention. This exception applies ONLY to
`nsretailb8fa09state`, not workload data. Re-tighten after deployment if access
works; otherwise record the remaining state-network risk and required stable
runner. Do not enable storage keys or grant broad tenant permissions.

**Resolved diagnosis, 2026-11-27T03:12Z:** this was not only egress/RBAC.
Inherited `MCAPSGovDeployPolicies` has enforced `modify` rules
`StorageAccount_PublicNetwork_Modify`, `AzureSQL_PublicNetwork_Modify`,
`KeyVault_PublicNetwork_Modify`, and `CosmosDB_PublicNetwork_Modify`, which
rewrite `publicNetworkAccess` to `Disabled`. Exact policy definitions were
read and the actual state account remained Disabled even after the authorized
default-action exception. Both Entra CLI blob access and Terraform backend
initialization return403 AuthorizationFailure. The state firewall was restored
to **Deny**, shared keys/anonymous blobs remain disabled.

The public-mode path was blocked; the user subsequently approved private
backends and the private runner has resolved state connectivity. No exclusion
tag, policy modification or exemption was created. No workload compute/database,
image publication, cloud dataset or model invocation has occurred.

### All validation checks pass (bootstrap only)

- [x] Bicep compile, authenticated subscription validation and what-if.
- [x] No Node.js runtime: state bootstrap has no app/runtime.
- [x] Existing final Python container/package build verified.
- [x] Static state RBAC and inherited policy review.
- [x] Record actual validation commands, timestamps and preview changes.

## 1. Scope and approval

Continue the existing retail implementation and deploy a private-backend Azure
test deployment. User-selected subscription:
`<HUB_SUBSCRIPTION_ID>`. Selected region: Sweden Central;
do not silently substitute another region.
Private deployment is authorized. Destructive changes, DR failover and fault
injection remain unauthorized.

The user requested test deployment and selected private backends after the
governance blocker. No application deployment is
claimed until application data-plane and business probes succeed.

## 2. Existing architecture

Terraform; App Service storefront/history, AKS catalog/orders, Container Apps
mock payments/profiles, Functions fulfillment, SQL/Cosmos/PostgreSQL/MySQL,
Managed Redis, Service Bus, DNS, Key Vault, ingress/WAF and observability.
Foundry prompt agent with Microsoft Copilot managed harness remains selected;
preview/model/publication gates must be resolved separately.

## 3. Preparation

- Existing subscription context was read successfully: Enabled, tenant
  `<TENANT_ID>`. This is not a role/permission proof.
- After explicit preflight approval, registered Microsoft.Quota and the missing
  Microsoft.Cache, Microsoft.DBforMySQL, Microsoft.DBforPostgreSQL and
  Microsoft.Sql providers. These are subscription metadata changes, not deployed
  resources. No quota increase was requested.
- Scoped preflight at 2026-11-26T16:12Z: Compute total vCPU and DASv5 family
  quotas each 100, usage 0; exact Standard_D2as_v5 SKU has no subscription
  restriction in Sweden Central. This is not a capacity reservation.
- Network reports 1,000 VNets, 1,000 Standard IPv4 addresses and 500 NAT gateways,
  usage 0 for each. Container Apps reports 50 managed environments, usage 0.
  Complete remaining service checks before declaring capacity validated.
- Microsoft.Web quota responses explicitly set isQuotaApplicable=false: do not
  use the generic 10-instance placeholder as verified App Service/Flex quota.
  B1 Linux location discovery includes Sweden Central. Installed CLI lacks
  list-flexconsumption-location-quotas; use the documented Web usage API rather
  than upgrading the shared machine or fabricating a memory limit.
- Current subscription-level management permission discovery includes wildcard
  actions with no exclusions. This does not prove data-plane access or authority
  to grant tenant-wide Graph permissions.
- Proposed workload group nsretailb8fa09-public-rg does not exist. No billable
  resource has been created.
- Refreshed static scan evidence: 111 passes, 52 unsuppressed findings, no
  parsing errors/skips (Checkov 3.4.6). Public endpoints,
  single-region/non-HA, platform encryption rather than CMK, and diagnostic
  schema limitations must be distinguished from actual missing controls. Do
  not blindly suppress all findings or call the release validated.
- Coding/release repairs proceeded under the existing implementation request
  and coordinator's bounded preparation approval. That response was not a new
  user approval of provisioning costs or tenant-wide Graph grants.
- Complete scoped authentication/role, region/SKU capacity and prerequisites.
- Prepare actual public configuration, cost changes and release evidence.
- Present the completed plan and consequential decisions for approval.

### Correctness repairs completed locally

- Split infrastructure, application release and business acceptance gates,
  eliminating the demand for post-deployment probes before infrastructure.
- Added explicit application/worker enablement; default remains off.
- Aligned App Service/EasyAuth/Front Door liveness on `/healthz`.
- Added exact HTTPS public-Origin validation behind Front Door.
- Added shared public NAT and computed runtime firewall/history rules.
- Added internal AKS LoadBalancer/DNS/subnet, application TLS and additive CA
  trust, plus a renderer for actual immutable images/config/identities.
- Repaired unreachable durable support ownership/expiry registry routes.
- Built a hash-verified, deterministic 49-wheel Linux/Python3.12 Functions ZIP;
  actual Linux import confirms both bindings without credentials/runtime.
- Added a public/private saved-plan wrapper requiring completed approval,
  actual validation, exact reviewed SHA256/configuration and an existing backend;
  deleting/replacing resources is rejected. Its apply guards were tested with
  isolated mock commands, not Azure. No live plan/apply/upload/rollout was run.

### Remaining deployment prerequisites

- Database principal/grant/schema bootstrap, TLS issuance/Secret publication,
  actual image/Functions publication, AKS rollout and business probes remain
  unperformed. The saved-plan wrapper does not implement these operations.
- Existing Entra application IDs, database/AKS administrator groups and a MySQL
  directory identity with separately approved Graph permissions are unresolved.
  Do not auto-grant tenant-wide directory permissions.

### User-selected public messaging and material cost change

The user selected Standard Service Bus with Entra-only authentication and no
messaging IP firewall for the public lab, instead of Premium's network
allowlists. Implemented: public defaults to Standard, optional public Premium
adds ACLs, and private remains Premium; local messaging keys remain disabled.

The public design retains Front Door Premium, private Redis, and an internal
Container Apps environment. The earlier $582.44 estimate is not the final
template cost. The selected Standard option has a provisional planning range
of $650-$850/month before AI, variable usage, scans/backup overage and any
further approved controls. The alternative Premium option was approximately
$1,300-$1,500/month. Stable egress adds a NAT/IP/traffic charge. Complete the
exact SKU/rate/quantity reconciliation before provisioning approval; these are
not quotes, cost caps or final spend approvals.

The current topology also includes three public-mode private DNS zones
(Redis/ACA/orders). Reusing the earlier reviewed rates and internal ACA LB/IP
allowance gives roughly $647/month before remote state, extra security controls,
AI and unmeasured usage. This is provisional arithmetic, not newly verified
pricing or authorization. The AKS outbound IP is replaced by the NAT IP rather
than billed twice. Private mode now has fourteen private zones and eleven
endpoint resources including the AKS-managed endpoint; no second region.

## 4. Validation and execution

Preparation must complete before `azure-validate` may set status `Validated`.
Then use `azure-deploy` for authorized deployment and recovery.

Local evidence: the final **54 Python tests** and **11 mocked Terraform plan
tests** passed. TLS cases exercised real HTTPS, rejected wrong hostname and
untrusted roots, and preserved service availability with an idle pre-handshake
TCP connection. PowerShell scripts parse. The actual final image imports with
ODBC18, libpq17+ and system CA roots; the current ZIP imports in Linux3.12 with
both Functions bindings. These are not Azure routing/identity/database/Functions-
host or purchase-to-fulfillment evidence.

Current local Functions artifact: `.local\release\retail-functions.zip`,
13,268,937 bytes; SHA256
`9e5d943407562bf5b791683843fe615981a70314fe8d51756e879dc744b607c8`.
No image registry digest exists yet; a local image ID is not a published OCI
manifest digest. The idle local preview was stopped at the user's request;
ports 4173-4178 and owned service processes were verified stopped. Volume data
was preserved.

## 7. Validation Proof

### Executed storefront and cleanup, 2026-11-28

The reviewed `e6672e0...` plan completed through fresh image/ZIP, baseline,
live-host and private/no-delete gates. Strict post-apply Functions identity
reconciliation succeeded. ARM confirms the successor `6214b0f2...` web image,
Running/alwaysOn=true. Direct Functions host and actual orders pod are healthy;
payment/profile private liveness pass. Front Door caching is disabled and
anonymous root/`/.auth/me` remain401. Genuine Firefox post-rollout header/checkout
proof still requires the user's existing session; the shared panel has no Zava
login and is not equivalent evidence.

Original browser order `ORD-FEBCC6CF7007443E` remains paid with matching
journal/event but no publication/receipt/notification at04:10Z,109054 older
events ahead. Post-rollout queue active1/dead-letter1; approved metadata-only
peek identified a different fixture event, `MaxDeliveryCountExceeded` after10
deliveries. No payload inspection, lock, receive, delete, replay or priority change.
Temporary diagnostic receiver and registry push roles removed/absence verified.
The four exact runner maintenance assignments and DB-admin group membership
are removed; live ARM/directory checks confirm absence. Source defaults future
deployment roles off, with two mocked regressions passing. Idle runner is
deallocated; apps retained, not torn down. This does not certify all backlog
events recovered or every issued credential immediately invalidated.

### Successor storefront validation, 2026-11-28

Reviewed saved-plan SHA256
`e6672e0c5fab356acf6463df6f7d2088e4325b9f8628b92abd41422b6f1e7989`:
146 no-ops/4 updates, zero additions/deletions, role, SKU or network changes.
Only web uses successor `6214b0f2...`; all other images and Functions ZIP are
unchanged. Additional updates restore existing always-on settings, Functions
telemetry and Dedicated Blob diagnostics, and normalize public CA line endings.
Explicit comparison confirmed the CA certificates are identical after line-ending
normalization. SQL assessment and Defender private scanner access are no-ops,
not removed. Runtime boundary reviewer verifies both governance settings.

Canonical Terraform recipe preflight on the private runner passed every applicable
check (init/fmt/validate/full-refresh plan/state/templates; optional main.tfvars
file absent). Actual-plan Checkov:119 passed/39 previously individually reviewed
lab findings, zero skips/parsing errors, unchanged set. Terraform mocked suite:
16 passed; full unittest suite:64 passed; storefront Node regressions:5 passed.
Production runtime remains Python3.13 containers/Python3.12 Functions; Node.js
is test tooling only, not a deployed runtime.

The private runner built the final static-only web layer and verified its
files equal reviewed source and UID10001. Published digest
`sha256:6214b0f29dfab81b149b3c0ea6fe6e6b3af789b7d4a4bafd22f9396d44bfca84`
was scanned at03:59Z, then rescanned before apply readiness. Same13 no-fix
OS advisories/53 matches; zero CRITICAL/fixable HIGH/Python findings, complete
OS/Python package coverage. This is the specifically approved private-lab
disposition, not a clean scan. Temporary registry-only AcrPush was removed and
absence verified. Existing runtime registry pull grants remain.

AKS and PostgreSQL resumed after the pause; actual orders deployment rollout
and direct Functions host Running/both active bindings pass. The source bundle
hash is `dd2ce14a5c5c0455d0f81b98e5ec374fb2f14150b543b4453cda0556d348a869`.
Target subscription, tenant and existing Sweden Central resource group were
rechecked. No identity fabrication, Graph grant or backlog bypass. The user's
Firefox has a real signed-in session; browser UI confirmation follows rollout.

### Verified executed outcome, 2026-11-27

The finalc11c3d... plan applied successfully, including the strict post-apply
managed-identity reconciliation. Actual host Running; both function names
present and triggers_disabled=false. All five pre-activation candidate events
now have published timestamps and subsequent fulfilled orders/receipts/
notifications. Actual Service Bus-trigger traces show successful consumer
executions (sample65–68ms). Last queue active/dead-letter counts0/0;
SQL pending outbox178,931, native used1,263,730,688 bytes of10GiB. Post-activation
paid/duplicate payment/decline/Cosmos component checks pass (samples347ms/
1598ms payment round trips). Preserved runner evidence is listed in
`docs/deployment.md`; latest probe-only source bundle is
e5782d340c3700f25449a441ae7944199abdadbd21da66bf34d3d92d66833e69.
All three bounded loader units are inactive/PID0 and no loader container remains.
Both Function/staging and state storage remain public-disabled/key-disabled/
anonymous-disabled/default-Deny. Temporary staging/Cosmos writers are gone;
existing private operator-runner deployment/database administration access
remains explicit, not granted to an assessment agent.

The remaining current-scope blocker is customer browser verification: genuine
Entra sign-in rejected the connected account as absent from the selected tenant.
The coordinator is obtaining an existing tenant account; no guest invitation,
Graph grant or tenant-auth relaxation was made. Do not equate fixture fulfillment
with fresh browser checkout or a drained backlog. The subsections below retain
validation history; superseded/unapplied plans are not current deployed state.

### Final fulfillment activation after warm serving, 2026-11-27

Exact saved plan
c11c3dd8ab10474ca8ee582ff29137e7b97020c0c70cec3de3a81132e902d7b9:
146 no-ops/4 updates, zero creates/deletes/role/SKU/cost changes. Actual
private/keyless/Entra/immutable-artifact boundaries pass, including the deployed
min1/max2 ACA floor/ceiling. Fresh canonical Terraform recipe preflight passed
all applicable checks. Actual-plan Checkov119 PASS/39 individually dispositioned
findings/zero skips and parse errors, unchanged reviewed set. Existing immutable
build/scan proofs apply; the apply helper repeats the digest-bound artifact scan
immediately before apply. Full `.venv` suite63 PASS; Terraform mocked suite16 PASS.
Static/live identity roles unchanged; Python3.13 containers/Python3.12 Functions,
Node.js N/A. Source bundle
3d8639fc914c5de44733bcb1a261e02717bfcc21c44c4bdce68a800f72141c86.

The warm plan d50b48... applied successfully; both live ACA resources report
min1/max2 and three post-load component probes passed. Reproduced AzureRM4.81
hidden key reinjection is now corrected after every controlled runtime apply.
The reconciliation helper verifies exact managed identity/account/trigger phase
and refuses unfamiliar connections or unrelated changes; it does not enable keys
or suppress drift. Live host is healthy after removal. Full baseline receipt
precedes all worker mutations. Five pending fixture event IDs will be captured
before activation, then checked for real post-activation outbox publish, order
fulfillment, receipt and notification commits.

### Approved warm synchronous replicas, 2026-11-27

Fresh canonical Terraform preflight passed init/fmt/validate/plan/private state/
authentication and unresolved-template checks. Exact saved plan
d50b48cd7874cfc46048deb0e4eb2fc980ff74237988390c62cb29c47d6c980e:
144 no-ops/6 updates, zero creates/deletes/role/SKU/region/auth changes.
The only new resource delta is each ACA minimum0-to-1 with max2 unchanged;
Functions flags stay disabled. Existing CA/Insights/diagnostics normalizations
remain. Boundary reviewer additionally enforces the warm floor and scale ceiling.
Raw actual-plan Checkov119 PASS/39 individually dispositioned findings/
zero skips and parse errors, unchanged approved set. Existing immutable
artifact build/scan and62-test proofs apply (no app image or ZIP changed).
Local actual `terraform test -no-color`:16 mocked plans PASS, including a new
assertion that both enabled synchronous roles have min1/max2. The earlier
Windows filter attempt selected zero tests and is not counted as evidence.
Static/live identity roles remain unchanged; Python3.13 containers/Python3.12
Functions, Node.js N/A. Source bundle
fdbd49acdb1aeb5ff8b9533e1514166e46a66a0274ac38457ea4019bd5c3a091.
The existing runtime apply helper runs a fresh digest-bound artifact gate before
execution. Baseline receipt is complete; both host functions are verified live.

### Refreshed activation validation after full baseline, 2026-11-27

Fresh canonical Terraform preflight passed all applicable checks after host-storage
remediation; no Node.js runtime exists (Python3.13 containers/Python3.12 Functions).
Exact saved plan46ed2718b702278c3a39663258cdadbcf933b27966c6bf77907ffbbc4f11f4f1:
146 no-ops/4 updates, zero creates/deletes/role/SKU/cost changes. Actual boundary
review and raw Checkov119 PASS/39 individually dispositioned findings/zero skips
and parsing errors match the reviewed set. Fresh artifact gate again reports53
accepted OS matches, no new blockers. All AKS manifest objects pass server dry-run;
orders has1 available replica. Existing immutable build and62-test proofs apply.
Functions setting deltas are precisely the two disabled flags true-to-false plus
CA/Insights normalization; web/history CA and Blob diagnostic API normalization
remain the only other changes. Actual static/live worker storage and queue-scoped
roles were rechecked; no permission additions. Source bundle
4ffdcfa742845cd424c4c0030b34343be99405cdec17ab6261b9a5f85a775509
contains the live-host and complete-volume activation guards.

All three roles have final successful cloud-readback markers. Durable runner
receipt `/opt/retail/private-volume-baseline-evidence.json`, timestamp
2026-11-27T08:57:49Z, records every logical table hash before worker mutation:
SQL10k products/1m orders/1m intents/980k payments/980k outbox/800k receipts/
800k notifications; PostgreSQL100k profiles and Cosmos10k products. MySQL remains
staged/unloaded. The actual host is Running and its private `/admin/functions`
lists exactly fulfill_order/publish_outbox. Both triggers remain disabled;
the refreshed plan is not yet applied.

### Host-storage authentication remediation, 2026-11-27T08:46:21Z

The private host was not healthy despite successful SCM publication. Its actual
Storage exception reported a MAC-signature mismatch. Live app settings contained
a legacy base `AzureWebJobsStorage` key connection alongside the correct
identity prefix. The checked guarded reconciliation helper removed only that
recognized base setting, preserved every other setting and both disabled flags,
and verified the resulting configuration. No keys/public access/RBAC were enabled.
Private `/admin/host/status` reports Running, version4.1055.300.26527; runtime
traces independently show Host started and Job host started at08:46:21Z.
Source bundle885527386bf9de74593aadeebe4c225ddf9961db58e2132568c43ad45df34a31
includes the reconciliation and complete-dataset activation guard.
Two focused guard regressions pass; full existing-environment suite62 PASS.
The Terraform saved plan below has not been applied; the trigger-disable
boundary remains intact until every role's final cloud readback succeeds.

### Private fulfillment activation, 2026-11-27T08:29:44Z

- Recipe: Terraform on the existing private runner; source bundle
  `cc9d2052b834e79bbc0cbc65ccbe675dd2a567bbfe075cdb3d9f318dc00cca77`.
  The copied canonical Terraform preflight passed CLI presence/auth, init,
  formatting, validate, saved plan, state access and unresolved-template scan.
  `main.tfvars.json` check is N/A: this recipe uses generated
  `private.auto.tfvars.json`, parsed successfully by the packager and Terraform.
- Exact saved-plan SHA256:
  `03ca4edf564e425c1410306df9a0f47d574d1fa0330f1cc23020884465fd0e34`.
  `review-private-runtime-plan.py` passed private/keyless/Entra, no-delete,
  P0v3, exact approved image/ZIP/public CA and publication-receipt boundaries.
  There are146 no-ops/4 updates, zero creates/deletes/role changes:
  the two Functions trigger flags change true-to-false, while existing CA,
  Insights and Blob diagnostic API representations normalize. No cost/SKU,
  region, public-access, authentication or identity-trust change.
- Fresh actual-plan Checkov:119 pass/39 raw findings/zero skips/parsing errors,
  matching the individually dispositioned set below. No blanket suppression.
  Existing `auth_settings_v2`/private caller boundaries are independently
  asserted by the runtime reviewer; unsupported scanner logic is not a pass.
- `scan-private-images.sh`: `PRIVATE_LAB_ARTIFACT_GATE_PASS`,53 individually
  accepted no-fix OS matches, zero new/unlisted/fixable HIGH, CRITICAL or Python
  blockers. Same immutable image and49 pinned Functions dependencies; no app
  code/image rebuild was required for the SQL client-ID principal repair.
  `.\.venv\Scripts\python.exe -m unittest discover -s tests`:60 pass.
- Existing-image build/native-library proofs remain applicable; deployed
  workload SQL/Cosmos/payment/Vault component operations were exercised.
  AKS orders has1 available replica and `kubectl apply --dry-run=server -f
  orders.yaml` validates every unchanged manifest object. Python3.13 containers/
  Python3.12 Functions; no Node.js runtime exists in this application.
- **Static RBAC verified:** worker queue-scoped Service Bus Sender+Receiver,
  Functions account-scoped Blob Data Owner/Table Contributor, telemetry
  resource-scoped Metrics Publisher. Orders Cosmos reader and SQL named-table
  grants; payment secret-specific Vault reader/SQL payment-table grants;
  profile PostgreSQL named-table grants; web Redis access remain unchanged.
  No new roles. Operator bootstrap replay confirmed serving DDL denial.
- **Separate execution gate:** `apply-private-runtime.sh` requires the final
  successful cloud hash-readback marker for orders/profile/catalog and the
  exact approved Blob fingerprint before allowing fulfillment. SQL baseline
  is still loading; validation does not authorize applying early or claim
  that any of the180,000 pending fixture events has been processed.

### Private publication host repair, 2026-11-27

Fresh saved plan SHA256:
`f768f98cb1028fe2d194e00aefd8b78555d6a54116d96d0f11c67918ca4ef765`.
Zero creates, four updates,146 no-ops, zero deletes/replacements.
Actual diff review: Functions enabled host/two disabled-trigger settings;
web/history only normalize the existing public CA app setting; Blob diagnostics
only API-normalize destination type. No secret value, identity, network
boundary, SKU or role changed. Actual `terraform validate`/saved plan and
runner recursive `fmt -check` pass. Local16 mocked plans pass, including the
new host-on/triggers-off publication regression. Previously passing application/
artifact builds remain byte-identical.

Actual-plan scanner remains119 PASS/39 individually dispositioned findings/
zero skips/parsing errors. Runtime boundary verifier passes; both explicit
trigger-disabled settings are true. This is not a clean scanner attestation.
The existing full recipe preflight/state authentication proof is unchanged;
the fresh plan initialized and read that same private MSI backend again.
Microsoft Learn `azure-functions/disable-function` confirms the exact
`AzureWebJobs.<FUNCTION_NAME>.Disabled=true` control. Publication, trigger
discovery and real business processing remain post-apply checks.

### Approved private runtime release, 2026-11-27

Saved plan SHA256:
`eb7ec6653031ce9886b84f557332f6e64bc4f83de06b9e63f0d65870fdce457f`.
Six creates (two ACA apps, two secret-scoped reader assignments, private
Functions/SCM endpoint and edge route), five non-destructive updates, 139 no-ops,
zero deletes/replacements. Function trigger remains disabled during publication
and dataset preparation. History stays disabled because MySQL is deferred.
The only new persistent permissions are individual Vault-secret reader roles
for web and payment; no broad Graph, subscription or database grant is added.
Temporary runner Vault writer is scoped to this lab Vault and removed by
the credential script even when an operation fails.

The official Terraform recipe preflight executed on the private runner:
CLI/authentication, Entra/MSI remote init, format, validate, actual plan, state
and unresolved-template scan all PASS. The unused `main.tfvars.json` check is
SKIP; Terraform parsed the actual private JSON. Local `terraform test` is
15 PASS; Python application/advisory regression suite is 58 PASS. No Node.js
application runtime exists; Python container and Functions3.12 import/native-
driver proofs remain valid because neither application artifact changed.

Actual runtime-plan Checkov:119 PASS/39 individually dispositioned lab
findings/zero skips/parsing errors. These are the same exact check/resource
pairs previously reviewed, not a clean scan. `review-private-runtime-plan.py`
emitted `PRIVATE_RUNTIME_BOUNDARIES_VERIFIED`: all private/Entra/keyless
boundaries, exact five approved image digests, exact Functions ZIP SHA256,
P0v3, internal CA match and no destructive action. Explicit auth-v2 assertions
cover the scanner's unsupported App Service auth-v2 check.

`scan-private-images.sh` emitted `PRIVATE_LAB_ARTIFACT_GATE_PASS`: all17
container manifest packages and49 Functions pinned versions covered;53
individually accepted no-fix OS HIGH matches, zero CRITICAL or Python HIGH/
CRITICAL findings. Functions has zero HIGH/CRITICAL. Raw reports remain saved.
Scanner reruns before apply and fails on a new/fixable/unlisted finding or
changed digest.

`prepare-private-tls.sh` verified the orders certificate hostname/issuer and
expiry. Only the public CA crossed ARM; private keys remain protected on the
runner. Rendered AKS manifest SHA256
`350d6b7047015f2b0d195a88059a27b1d0addcc136b93b9c6d5df47811358df2`.
Actual Entra MSI Kubernetes access succeeded; kubectl/server versions both
1.36.5. `kubectl apply --dry-run=client -f orders.yaml` validated namespace,
service account, deployment, internal Service, ingress policy and ConfigMap;
`PRIVATE_KUBERNETES_MANIFEST_VALIDATED` confirmed completion. No rollout yet.

Static RBAC review: queue-scoped Bus send/receive for fulfillment; secret-
scoped Vault read for web/payment; ACR pull for serving identities; collection-
reader Cosmos role for orders; Redis data policy for web; Blob/Table roles
for Functions; named-table SQL/PG grants were independently bootstrapped and
effective DDL denial verified. The runner is not added as an authorized
application caller for testing. Subscription/location are the previously
explicitly selected values, unchanged; same existing RG/ACA environment/state.

### Completed web infrastructure / deferred activation, 2026-11-27

Final staged plan SHA256:
`d8ae624458f0bd1233af62bf876873416e6ab6d8cb6b36c9660331517cb4b0bc`.
Zero creates, two non-destructive updates, 142 no-ops, zero deletes. The
route resource is absent and origin explicitly disabled. Existing updates are
the provider/API-normalized Functions Insights setting and Blob diagnostic
destination type; no application or ingress activation is proposed.
Authoritative private-runner Terraform preflight PASS on every applicable
step, absent unused main.tfvars SKIP. Local 15 mock plans PASS, including
infrastructure route deferral and explicit-release route activation.
Full Python suite 56 PASS, including explicit PostgreSQL trust-bundle tests.
Fresh actual-plan scan retains 119 PASS/39 individually dispositioned lab
findings and no skips. Boundary reviewer verifies disabled origin, absent
route, disabled runtimes, private/keyless services and no destructive action.
Static role assignments are unchanged; no new permissions/Graph grants.

The corrected runtime image now loads the actual ODBC shared library, not
just its driver registration; `libgssapi-krb5-2` is an explicit dependency.
Removing curl had otherwise exposed that missing driver dependency, and it
was fixed before any runtime activation. Pip and curl are removed after
installation. All 17 image manifest dependencies are verified in the scan;
53 HIGH OS-package findings remain, zero CRITICAL and no vulnerable Python
packages. All are retained, not suppressed or cleared for activation.
Functions ZIP `e4d6a115401430d4a14001e740831a08db3d6cfccdd23d6c709bafdaf99fe7c8`
is 13,269,050 bytes, 49 hash-pinned wheels, zero HIGH/CRITICAL. Not deployed.

### P0v3 approved fallback infrastructure scope, 2026-11-27

After actual S1 failed 409/03029, the approved P0v3 fallback was freshly
planned with SHA256
`76ac22b246e71ed2d46ac14df5b24fc5a90939dc01afb7ee028d55ffd97d16ed`.
Seven creates, two non-destructive updates, 136 no-ops, zero deletes.
The same authoritative Terraform preflight ran again on the private runner:
all applicable checks PASS; absent unused `main.tfvars.json` SKIP. Terraform
parses the actual deployment tfvars. Fresh actual-plan scan retained
119 passes/39 individually dispositioned infrastructure findings, zero skips;
independent boundary review emitted `PRIVATE_INFRASTRUCTURE_BOUNDARIES_VERIFIED`.
Only SKU input changed from S1 to P0v3; static roles and application build/test
evidence below remain unchanged. No runtime, model, DR or fault activation.

### S1 additive infrastructure scope, 2026-11-27

- Exact saved plan SHA256:
  `1593beb044a83af21a4ab9aa6ea7fdb70dafce4a278335390ccede2fb9586ba3`.
  Seven creates, two updates, 136 no-ops; no deletes/replacements.
  The AKS Defender-removal proposal was eliminated before apply.
- Authoritative Terraform recipe preflight ran on the private runner:
  Terraform/CLI, authentication, remote init, recursive formatting, schema,
  plan, state read and template resolution all PASS. `main.tfvars.json` check
  is SKIP because that file is not used; actual `terraform.tfvars.json` was
  parsed by Terraform using the approved S1/private inputs.
- Local `terraform fmt -check`, `validate`, and all 15 mocked plans PASS.
  Application regression suite: 54 PASS. No Node application runtime;
  the app/Functions are Python and activation remains false.
- Fresh actual-plan scan: 119 PASS / 39 retained lab findings, zero skips.
  CKV_AZURE_13 does not support these auth-v2 blocks; explicit actual-plan
  assertions verify both apps require Entra authentication/HTTPS and are
  private and disabled. All listed infrastructure findings have the individual
  dispositions above; this is not a clean dependency/security attestation.
- `review-private-plan.py` emitted
  `PRIVATE_INFRASTRUCTURE_BOUNDARIES_VERIFIED`: private/keyless services,
  Entra-only SQL/PostgreSQL, all runtime flags false and no deletion.
  No new role assignment is proposed; existing resource-scoped identities
  remain unchanged. No subscription/tenant-wide permission or policy change.
- Image remediation reduced findings to 62 HIGH / zero CRITICAL, but those
  HIGH findings remain unresolved. Image publication does NOT authorize
  runtime activation; schema, publication and business recovery are unverified.

**Backend-only recovery, 2026-11-27:** user-directed App Service deferral.
Actual MSI remote-state init/read, format/schema validation and saved plan
succeeded; 17 creates/1 retention update/120 no-ops, zero deletes/replacements.
Plan hash above. Actual Checkov 94 pass/29 residual failures, no skips;
the exact infrastructure-only dispositions above still apply. Boundary script
returned `PRIVATE_INFRASTRUCTURE_BOUNDARIES_VERIFIED`, including no App Service
provisioning. All 15 mock tests pass. No Python runtime source/artifact changed;
the existing 54 passing application tests/Linux import evidence remains current.
Preserved Azure-assigned PostgreSQL zone, required Storage service endpoint and
Web subnet delegation; removed empty private AKS API profile drift. The only
existing-resource update adds seven-day Blob/container retention via ARM.
No API-cluster update, region change, policy deviation or App Service retry.

**Private retail infrastructure, 2026-11-27:** actual runner commands:
`az login --identity`, selected subscription, Entra/MSI `terraform init`,
`terraform state list`, `terraform validate`, and `terraform plan
-out=/opt/retail/private.tfplan` succeeded. Terraform 1.17.2/Azure CLI 2.93.0.
Current saved-plan hash/counts are recorded above. Local `terraform fmt
-check`, `terraform validate`, `terraform test -no-color`: PASS, 12 tests.
`.venv\Scripts\python.exe -m unittest discover -s tests -q`: PASS, 54 tests;
system Python initially lacked azure.servicebus, so validation was repeated
with the existing project environment rather than installing into shared Python.

Actual plan Checkov 3.4.6: 117 passed/41 failed/0 skips; exact dispositions
above, no clean-scan claim. `review-private-plan.py` returned
`PRIVATE_INFRASTRUCTURE_BOUNDARIES_VERIFIED`. The two Checkov App Service
auth-v2 exceptions were independently covered by actual-plan assertions.
No unapproved public/key-based runtime access or destructive action found.
Existing Linux Functions 3.12 import/target-wheel and native container import
proof remains current: this phase changes infrastructure, not runtime artifact
bytes. RBAC review covered every service identity, queue-scoped Bus rights,
container-reader Cosmos rights, ACR pulls, and lab-runner boundaries.

The Terraform recipe PowerShell helper defect remains; equivalent actual
runner commands were used, not fabricated helper success. No AZD template
variables or Node.js runtime are present. The post-apply DNS/effective-policy/
RBAC checks and independent application release gates are still required.

**Private runner, 2026-11-27T03:45Z:** actual authenticated Terraform init,
fmt-check, validate and saved plan PASS. 18 creates/0 updates/0 deletes; VM has
no public IP, NSG denies inbound, scoped deployment roles reviewed.
Ubuntu/version/quota evidence above; no Node/runtime in bootstrap.
The supplied validate-terraform.ps1 was attempted but its `$Args` parameter
collides with PowerShell's automatic `$args`, forwarding no Terraform command.
Direct equivalent commands succeeded; helper failure is not hidden.
Fresh local bootstrap has no state yet; state-list is not applicable until
first apply. Saved plan SHA256
`6803cd8391af649738968ecd9452e1f78dc0bb09e4313a62a4ca08380ed59462`.
Existing Python artifact builds already passed. Policy public-network rules
are respected by private endpoint/keyless state; no policy exclusion.
Validation applies ONLY to `infra\runner`, not the retail workload.

**Bootstrap only, 2026-11-27T03:04Z:** the azure-validate workflow was run,
using `validate-deployment.ps1 -Scope sub -Location swedencentral -Template
infra\state-bootstrap\main.bicep -Parameters
.local\release\state-bootstrap.parameters.json -Subscription
<HUB_SUBSCRIPTION_ID>`.
CLI/auth, Bicep compilation, authenticated ARM validation and what-if all PASS;
preview **6 Create / 0 Modify / 0 Delete**. The new state RG does not exist.
No runtime is deployed in this bootstrap; Node.js check not applicable.
The existing Python image/Functions artifact had passed real Linux checks.
Static RBAC: Blob Data Contributor for current operator on this dedicated
state account only; no tenant role/Graph grants or account keys.
Inherited governance was read: Classic/blocked VM SKUs/SQL non-Entra denies do
not conflict with this TLS/encrypted/keyless, IP-restricted StorageV2 bootstrap.
Role/parameter IDs were checked against the selected subscription/tenant.
Bootstrap apply `nsretailb8fa09-state-bootstrap` succeeded. State storage ARM ID:
`/subscriptions/<HUB_SUBSCRIPTION_ID>/resourceGroups/nsretailb8fa09-state-rg/providers/Microsoft.Storage/storageAccounts/nsretailb8fa09state`.
Retail application validation remains pending; no retail compute/database has
been deployed yet. The two tenant-only apps and lab admin group were created
without tenant roles/Graph grants. Exact identifiers are in the ignored
`.local\release\lab-identities.json`; no secrets exist there.

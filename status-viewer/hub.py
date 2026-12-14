"""Hub module: the shared-services resource group created by infra-bicep/modules/production-platform.bicep.

The hub lives in its own subscription/resource group (deployments.json -> "hub"), so it is read with its own
lookups. Resource names follow the Bicep: <prefix>-hub-vnet, -fw, -fwp, -bastion, -dnsr, -fw-pip, -bastion-pip.
Sentinel is onboarded on the *workload* Log Analytics workspace (hub-spoke-links.bicep), so it is read from the
workload subscription. A missing hub resource group is a normal "Not deployed" state, never an error.
"""
from concurrent.futures import ThreadPoolExecutor

from azure_client import LookupFailure
from components import _badge, _bad, _card, _g, _is, _lookup_badge, _primary

HUB = "/subscriptions/{hsub}/resourceGroups/{hrg}/providers/Microsoft.Network/"
NET = "api-version=2024-05-01"


def _run(state):
    return "ok" if _is(state, "Succeeded") else ("unknown" if state is None else "bad")


def _prov(p):
    return _g(p, "properties", "provisioningState")


def _active(run, state):
    return _badge("Active" if run == "ok" else f"State: {state}", "ok" if run == "ok" else "bad")


def ev_firewall(r):
    p, err = _primary(r)
    if err:
        return err
    run = _run(_prov(p))
    tier = _g(p, "properties", "sku", "tier")
    badges = [_active(run, _prov(p)),
              _badge(f"SKU {tier or '?'}", "ok" if _is(tier, "Premium") else "info"),
              _badge(f"{len(_g(p, 'zones', default=[]))} zones" if _g(p, "zones") else "No zones", "info")]
    badges.append(_badge("Policy attached", "ok") if _g(p, "properties", "firewallPolicy", "id")
                  else _badge("No firewall policy", "warn"))
    ip = _g(p, "properties", "ipConfigurations", 0, "properties", "privateIPAddress")
    return _card(run, "Filtering" if run == "ok" else f"State: {_prov(p)}", badges, [f"Private IP {ip}"] if ip else [])


def ev_dnsresolver(r):
    p, err = _primary(r)
    if err:
        return err
    run = _run(_prov(p))
    badges = [_active(run, _prov(p))]
    inbound = r.get("inbound")
    if _bad(inbound):
        badges.append(_lookup_badge("Inbound endpoint", inbound))
        facts = []
    else:
        ip = _g(inbound, "properties", "ipConfigurations", 0, "privateIpAddress")
        badges.append(_badge("Inbound endpoint ready", "ok") if _is(_prov(inbound), "Succeeded")
                      else _badge(f"Inbound: {_prov(inbound) or '?'}", "warn"))
        facts = [f"Inbound IP {ip}"] if ip else []
    return _card(run, "Resolving" if run == "ok" else f"State: {_prov(p)}", badges, facts)


def ev_bastion(r):
    p, err = _primary(r)
    if err:
        return err
    run = _run(_prov(p))
    badges = [_active(run, _prov(p)), _badge(f"SKU {_g(p, 'sku', 'name', default='?')}", "info")]
    return _card(run, "Ready" if run == "ok" else f"State: {_prov(p)}", badges)


def ev_ddos(r):
    ips = {"Firewall IP": r.get("fwpip"), "Bastion IP": r.get("bastionpip")}
    vnet = r.get("vnet")
    plan = not _bad(vnet) and bool(_g(vnet, "properties", "enableDdosProtection"))
    badges, covered, known = [], 0, 0
    for label, ip in ips.items():
        if _bad(ip):
            badges.append(_lookup_badge(label, ip))
            continue
        known += 1
        on = _is(_g(ip, "properties", "ddosSettings", "protectionMode"), "Enabled")
        covered += on
        badges.append(_badge(f"{label} protected" if on else f"{label} unprotected", "ok" if on else "warn"))
    if known == 0 and not plan:
        return _card("unknown", "Lookup failed", badges)
    if plan:
        badges.insert(0, _badge("DDoS Network plan on VNet", "ok"))
    return _card("ok", "Protected" if covered or plan else "Not protected", badges)


def ev_vnet(r):
    v, err = _primary(r, "vnet")
    if err:
        return err
    run = _run(_prov(v))
    badges = [_active(run, _prov(v))]
    peer = r.get("peer")
    if _bad(peer):
        badges.append(_lookup_badge("Spoke peering", peer))
    else:
        st = _g(peer, "properties", "peeringState")
        badges.append(_badge(f"Spoke peering {st or '?'}", "ok" if _is(st, "Connected") else "warn",
                             "Connected needs the spoke-to-hub peering from hub-spoke-links.bicep as well"))
    prefixes = _g(v, "properties", "addressSpace", "addressPrefixes", default=[])
    return _card(run, "Active" if run == "ok" else f"State: {_prov(v)}", badges,
                 [", ".join(prefixes)] if prefixes else [])


def ev_sentinel(r):
    s = r.get("main")
    if _bad(s):
        if "not found" in str(s):
            return _card("ok", "Not onboarded", [_badge("Sentinel not enabled on workspace", "warn")])
        return _card("unknown", "Lookup failed", [_badge(str(s), "unknown")])
    return _card("ok", "Onboarded", [_badge("Sentinel enabled", "ok"), _badge("Workspace in workload", "info")])


HUB_COMPONENTS = [
    {"id": "hfw", "title": "Azure Firewall", "subtitle": "PREMIUM / EGRESS", "icon": "vnet", "eval": ev_firewall,
     "requests": {"main": HUB + "azureFirewalls/{hp}-fw?" + NET}},
    {"id": "hdns", "title": "DNS Private Resolver", "subtitle": "INBOUND ENDPOINT", "icon": "vnet", "eval": ev_dnsresolver,
     "requests": {"main": HUB + "dnsResolvers/{hp}-dnsr?api-version=2022-07-01",
                  "inbound": HUB + "dnsResolvers/{hp}-dnsr/inboundEndpoints/inbound?api-version=2022-07-01"}},
    {"id": "hbastion", "title": "Bastion", "subtitle": "SECURE ADMIN ACCESS", "icon": "vnet", "eval": ev_bastion,
     "requests": {"main": HUB + "bastionHosts/{hp}-bastion?" + NET}},
    {"id": "hddos", "title": "DDoS IP protection", "subtitle": "PUBLIC IPS", "icon": "vnet", "eval": ev_ddos,
     "requests": {"fwpip": HUB + "publicIPAddresses/{hp}-fw-pip?" + NET,
                  "bastionpip": HUB + "publicIPAddresses/{hp}-bastion-pip?" + NET,
                  "vnet": HUB + "virtualNetworks/{hp}-vnet?" + NET}},
    {"id": "hvnet", "title": "Hub VNet + peering", "subtitle": "HUB NETWORK", "icon": "vnet", "eval": ev_vnet,
     "requests": {"vnet": HUB + "virtualNetworks/{hp}-vnet?" + NET,
                  "peer": HUB + "virtualNetworks/{hp}-vnet/virtualNetworkPeerings/to-spoke?" + NET}},
    {"id": "hsentinel", "title": "Sentinel", "subtitle": "SIEM ON WORKLOAD LOGS", "icon": "logs", "eval": ev_sentinel,
     "requests": {"main": "/subscriptions/{wsub}/resourceGroups/{wrg}/providers/Microsoft.OperationalInsights/workspaces/"
                          "{wp}-logs/providers/Microsoft.SecurityInsights/onboardingStates/default?api-version=2024-03-01"}},
]
HUB_IDS = [c["id"] for c in HUB_COMPONENTS]


def _summary(cards):
    order = ["unavailable", "degraded", "unknown", "healthy"]
    live = [c for c in cards if c["state"] != "off"]
    return next((s for s in order if any(c["state"] == s for c in live)), "off")


def not_deployed_cards():
    return [{"id": c["id"], "title": c["title"], "subtitle": c["subtitle"], "state": "off", "status": "Not deployed",
             "badges": [], "facts": []} for c in HUB_COMPONENTS]


def hub_doc(hub, workload, cards, deployed, lookup_failed=False):
    state = "unknown" if lookup_failed else (_summary(cards) if deployed else "off")
    text = "Hub lookup failed" if lookup_failed else (
        {"healthy": "All healthy", "degraded": "Resilience gaps", "unavailable": "Unavailable",
         "unknown": "Partly unknown", "off": "Not deployed"}[state] if deployed else "Not deployed")
    return {"configured": True, "deployed": deployed, "lookupFailed": lookup_failed, "state": state, "status": text,
            "label": "Hub module", "resourceGroup": hub["resourceGroup"], "region": hub.get("region", workload["region"]),
            "components": cards}


def collect_hub(reader, dep, io_pool=None):
    """Return the hub document, or None when the deployment has no hub configured."""
    hub = dep.get("hub")
    if not hub:
        return None
    fmt = {"hsub": hub["subscription"], "hrg": hub["resourceGroup"], "hp": hub["prefix"] + "-hub",
           "wsub": dep["subscription"], "wrg": dep["resourceGroup"], "wp": dep["prefix"]}

    def get(sub, tpl):
        try:
            return reader.get(sub, tpl.format(**fmt))
        except LookupFailure as exc:
            return exc

    try:
        reader._token(hub["subscription"])  # one `az` call instead of one per parallel lookup
    except LookupFailure:
        pass
    rg = get(hub["subscription"], "/subscriptions/{hsub}/resourceGroups/{hrg}?api-version=2021-04-01")
    if _bad(rg):
        if "not found" in str(rg):
            return hub_doc(hub, dep, not_deployed_cards(), False)
        cards = [{**c, "state": "unknown", "status": "Lookup failed", "badges": [_badge(str(rg), "unknown")]}
                 for c in not_deployed_cards()]
        return hub_doc(hub, dep, cards, False, lookup_failed=True)
    own = io_pool is None
    io_pool = io_pool or ThreadPoolExecutor(max_workers=16)
    try:
        def build(comp):
            base = {k: comp[k] for k in ("id", "title", "subtitle")}
            try:
                futs = {k: io_pool.submit(get, hub["subscription"] if "{wsub}" not in v else dep["subscription"], v)
                        for k, v in comp["requests"].items()}
                return {**base, **comp["eval"]({k: f.result() for k, f in futs.items()})}
            except Exception as exc:  # an unexpected payload must not break the page
                return {**base, "state": "unknown", "status": "Evaluation error",
                        "badges": [_badge(type(exc).__name__, "unknown")], "facts": []}
        with ThreadPoolExecutor(max_workers=len(HUB_COMPONENTS)) as pool:
            cards = list(pool.map(build, HUB_COMPONENTS))
    finally:
        if own:
            io_pool.shutdown()
    # An empty or mid-deletion resource group (firewall and VNet both missing) reads as not deployed.
    core = [c for c in cards if c["id"] in ("hfw", "hvnet")]
    if all(any("not found" in b["text"] for b in c["badges"]) for c in core):
        return hub_doc(hub, dep, not_deployed_cards(), False)
    return hub_doc(hub, dep, cards, True)

"""Component catalog: which ARM resources to read and how to turn them into status badges.

Every evaluator receives a dict of lookup results (parsed JSON or a LookupFailure) and returns
a card: {state, status, badges, facts}. State is one of healthy / degraded / unavailable / unknown.
Badge levels: ok (green), warn (amber), bad (red), info (neutral), unknown (grey).
"""
from azure_client import LookupFailure

BASE = "/subscriptions/{sub}/resourceGroups/{rg}/providers/"


def _g(d, *keys, default=None):
    for k in keys:
        if isinstance(d, dict):
            d = d.get(k)
        elif isinstance(d, list) and isinstance(k, int) and -len(d) <= k < len(d):
            d = d[k]
        else:
            return default
        if d is None:
            return default
    return d


def _bad(x):
    return isinstance(x, LookupFailure)


def _badge(text, level, tip=None):
    return {"text": text, "level": level, "tip": tip}


def _region(name):
    return (name or "").replace(" ", "").lower()


def _public(value, label="Public access"):
    if value is None:
        return _badge(f"{label}: unknown", "unknown")
    off = str(value).lower() == "disabled"
    return _badge(f"{label} disabled" if off else f"{label} enabled", "ok" if off else "warn")


def _zone(is_zr, yes="Zone-redundant", no="Not zone-redundant"):
    if is_zr is None:
        return _badge("Zones: unknown", "unknown")
    return _badge(yes if is_zr else no, "ok" if is_zr else "warn")


def _replica(regions, home, none_text="No other-region copy", tip=None):
    others = sorted({_region(r) for r in regions if r and _region(r) != _region(home)})
    if others:
        return _badge("Replica: " + ", ".join(others), "ok", tip)
    return _badge(none_text, "info", tip)


def _lookup_badge(name, err):
    return _badge(f"{name}: lookup failed", "unknown", str(err))


def _card(run, status, badges, facts=None):
    """run: 'ok' | 'bad' | 'unknown' (is the component running?)."""
    if run == "unknown":
        state = "unknown"
    elif run == "bad":
        state = "unavailable"
    elif any(b["level"] in ("warn", "bad") for b in badges):
        state = "degraded"
    else:
        state = "healthy"
    return {"state": state, "status": status, "badges": badges, "facts": facts or []}


def _primary(r, key="main"):
    v = r.get(key)
    if _bad(v):
        return None, _card("unknown", "Lookup failed", [_badge(str(v), "unknown")])
    return v, None


def _is(value, *ok):
    return str(value).lower() in {o.lower() for o in ok}


# ---------------------------------------------------------------- evaluators

def ev_frontdoor(r):
    p, err = _primary(r)
    if err:
        return err
    state = _g(p, "properties", "resourceState")
    run = "ok" if _is(state, "Active") else ("unknown" if state is None else "bad")
    badges = [_badge("Active" if run == "ok" else f"State: {state}", "ok" if run == "ok" else "bad"),
              _badge("Global edge (multi-region)", "ok", "Front Door is a global service served from many edge locations")]
    waf = r.get("waf")
    if _bad(waf):
        badges.append(_lookup_badge("WAF", waf))
    else:
        mode = _g(waf, "properties", "policySettings", "mode")
        enabled = _g(waf, "properties", "policySettings", "enabledState")
        on = _is(enabled, "Enabled")
        badges.append(_badge(f"WAF {mode or '?'}" if on else "WAF disabled", "ok" if on else "warn"))
    badges.append(_badge(f"SKU {_g(p, 'sku', 'name', default='?')}", "info"))
    return _card(run, "Active" if run == "ok" else f"State: {state}", badges)


def _plan_badges(plan):
    if _bad(plan):
        return [_lookup_badge("App Service plan", plan)], []
    sku = _g(plan, "sku", "name", default="?")
    cap = _g(plan, "sku", "capacity") or _g(plan, "properties", "numberOfWorkers")
    zr = _g(plan, "properties", "zoneRedundant")
    return [_zone(zr), _badge(f"SKU {sku} x{cap}" if cap else f"SKU {sku}", "info")], []


def ev_web(r):
    s, err = _primary(r)
    if err:
        return err
    state = _g(s, "properties", "state")
    run = "ok" if _is(state, "Running") else ("unknown" if state is None else "bad")
    badges = [_badge("Active" if run == "ok" else f"State: {state}", "ok" if run == "ok" else "bad")]
    pb, _ = _plan_badges(r.get("plan"))
    badges += pb
    badges.append(_public(_g(s, "properties", "publicNetworkAccess")))
    badges.append(_badge("No other-region copy", "info"))
    return _card(run, "Serving" if run == "ok" else f"State: {state}", badges)


def ev_functions(r):
    card = ev_web(r)
    if card["status"] == "Serving":
        card["status"] = "Processing"
    return card


def ev_history(r):
    s, err = _primary(r)
    if err:
        return err
    state = _g(s, "properties", "state")
    if state is not None and not _is(state, "Running"):
        return {"state": "off", "status": f"State: {state}",
                "badges": [_badge(f"State: {state}", "info"),
                           _public(_g(s, "properties", "publicNetworkAccess"))],
                "facts": ["History API is stopped"]}
    card = ev_web(r)
    auth = r.get("auth")
    if _bad(auth):
        card["badges"].append(_lookup_badge("Easy Auth", auth))
    else:
        on = _g(auth, "properties", "platform", "enabled")
        card["badges"].append(_badge("Easy Auth on" if on else "Easy Auth off" if on is False else "Easy Auth: unknown",
                                     "ok" if on else "warn" if on is False else "unknown"))
    return card

def ev_aks(r):
    c, err = _primary(r)
    if err:
        return err
    power = _g(c, "properties", "powerState", "code")
    prov = _g(c, "properties", "provisioningState")
    run = "ok" if _is(power, "Running") and _is(prov, "Succeeded", "Updating") else (
        "unknown" if power is None else "bad")
    pools = _g(c, "properties", "agentPoolProfiles", default=[])
    zones = {z for p in pools for z in (p.get("availabilityZones") or [])}
    nodes = sum(p.get("count") or 0 for p in pools)
    badges = [_badge("Active" if run == "ok" else f"{power}/{prov}", "ok" if run == "ok" else "bad"),
              _badge(f"Zones {','.join(sorted(zones))}" if len(zones) > 1 else "Not zone-redundant",
                     "ok" if len(zones) > 1 else "warn"),
              _badge("Private API server" if _g(c, "properties", "apiServerAccessProfile", "enablePrivateCluster")
                     else "API server public", "ok" if _g(c, "properties", "apiServerAccessProfile",
                                                          "enablePrivateCluster") else "warn"),
              _badge(f"{nodes} nodes / {len(pools)} pool(s)", "info"),
              _badge("No other-region copy", "info")]
    return _card(run, "Cluster running" if run == "ok" else f"{power}/{prov}", badges,
                 [f"Tier {_g(c, 'sku', 'tier', default='?')}"])


def ev_aca(r):
    a, err = _primary(r)
    if err:
        return err
    status = _g(a, "properties", "runningStatus") or _g(a, "properties", "provisioningState")
    run = "ok" if _is(status, "Running", "Succeeded") else ("unknown" if status is None else "bad")
    scale = _g(a, "properties", "template", "scale", default={})
    env = r.get("env")
    external = _g(a, "properties", "configuration", "ingress", "external")
    if external and not _bad(env) and _g(env, "properties", "vnetConfiguration", "internal"):
        external = False  # internal environment: "external" ingress is only reachable inside the VNet
    badges = [_badge("Active" if run == "ok" else f"State: {status}", "ok" if run == "ok" else "bad")]
    badges.append(_lookup_badge("ACA environment", env) if _bad(env)
                  else _zone(_g(env, "properties", "zoneRedundant")))
    badges.append(_badge("Internal ingress", "ok") if external is False else
                  _badge("External ingress", "warn") if external else _badge("No ingress", "info"))
    badges.append(_badge(f"Replicas {scale.get('minReplicas', '?')}-{scale.get('maxReplicas', '?')}", "info"))
    badges.append(_badge("No other-region copy", "info"))
    return _card(run, "Running" if run == "ok" else f"State: {status}", badges)


def ev_servicebus(r):
    n, err = _primary(r)
    if err:
        return err
    status = _g(n, "properties", "status")
    run = "ok" if _is(status, "Active") else ("unknown" if status is None else "bad")
    locs = [l.get("locationName") for l in _g(n, "properties", "geoDataReplication", "locations", default=[])]
    badges = [_badge("Active" if run == "ok" else f"State: {status}", "ok" if run == "ok" else "bad"),
              _zone(_g(n, "properties", "zoneRedundant")),
              _public(_g(n, "properties", "publicNetworkAccess")),
              _replica(locs, _g(n, "location"), tip="Service Bus geo-replication locations"),
              _badge(f"SKU {_g(n, 'sku', 'name', default='?')}", "info")]
    return _card(run, "Accepting" if run == "ok" else f"State: {status}", badges)


def ev_sql(r):
    s, err = _primary(r, "server")
    if err:
        return err
    state = _g(s, "properties", "state")
    db = r.get("db")
    run = "ok" if _is(state, "Ready") else ("unknown" if state is None else "bad")
    badges = []
    facts = []
    if _bad(db):
        badges += [_lookup_badge("Database", db)]
    else:
        dbs = _g(db, "properties", "status")
        if not _is(dbs, "Online"):
            run = "bad" if run == "ok" else run
        badges.append(_badge("Active" if run == "ok" else f"DB {dbs}", "ok" if run == "ok" else "bad"))
        badges.append(_zone(_g(db, "properties", "zoneRedundant")))
        sku = _g(db, "sku", default={})
        badges.append(_badge(f"SKU {sku.get('name', '?')}" + (f" {sku.get('capacity')}" if sku.get("capacity") else ""),
                             "info"))
        backup = _g(db, "properties", "currentBackupStorageRedundancy")
        if backup:
            facts.append(f"Backup storage: {backup}")
    badges.insert(1 if len(badges) > 1 else 0, _public(_g(s, "properties", "publicNetworkAccess")))
    links, fogs = r.get("links"), r.get("failover")
    if _bad(links) and _bad(fogs):
        badges.append(_lookup_badge("Geo-replica", links))
    else:
        regions = []
        for lk in (_g(links, "value", default=[]) if not _bad(links) else []):
            regions.append(_g(lk, "properties", "partnerLocation"))
        for fg in (_g(fogs, "value", default=[]) if not _bad(fogs) else []):
            for ps in _g(fg, "properties", "partnerServers", default=[]):
                regions.append(ps.get("location") or ps.get("id", "").rsplit("/", 1)[-1])
        badges.append(_replica(regions, _g(s, "location"), "No geo-replica / failover group"))
    return _card(run, "Online" if run == "ok" else f"State: {state}", badges, facts)


def ev_postgres(r):
    p, err = _primary(r)
    if err:
        return err
    state = _g(p, "properties", "state")
    run = "ok" if _is(state, "Ready") else ("unknown" if state is None else "bad")
    ha = _g(p, "properties", "highAvailability", "mode")
    badges = [_badge("Active" if run == "ok" else f"State: {state}", "ok" if run == "ok" else "bad"),
              _zone(None if ha is None else _is(ha, "ZoneRedundant"), "Zone-redundant HA",
                    f"HA {ha}" if ha and not _is(ha, "ZoneRedundant") else "No HA")]
    badges.append(_public(_g(p, "properties", "network", "publicNetworkAccess")))
    reps = r.get("replicas")
    if _bad(reps):
        badges.append(_lookup_badge("Read replicas", reps))
    else:
        badges.append(_replica([x.get("location") for x in _g(reps, "value", default=[])],
                               _g(p, "location"), "No cross-region replica"))
    geo = _g(p, "properties", "backup", "geoRedundantBackup")
    if geo:
        badges.append(_badge("Geo-redundant backup" if _is(geo, "Enabled") else "Backup: local only",
                             "ok" if _is(geo, "Enabled") else "info"))
    badges.append(_badge(f"SKU {_g(p, 'sku', 'name', default='?')}", "info"))
    return _card(run, "Accepting" if run == "ok" else f"State: {state}", badges)


def ev_mysql(r):
    p, err = _primary(r)
    if err:
        return err
    state = _g(p, "properties", "state")
    run = "ok" if _is(state, "Ready") else ("unknown" if state is None else "bad")
    ha = _g(p, "properties", "highAvailability", "mode")
    badges = [_badge("Active" if run == "ok" else f"State: {state}", "ok" if run == "ok" else "bad"),
              _zone(None if ha is None else _is(ha, "ZoneRedundant"), "Zone-redundant HA",
                    f"HA {ha}" if ha and not _is(ha, "ZoneRedundant") else "No HA")]
    badges.append(_public(_g(p, "properties", "network", "publicNetworkAccess")))
    reps = r.get("replicas")
    if _bad(reps):
        badges.append(_lookup_badge("Read replicas", reps))
    else:
        badges.append(_replica([x.get("location") for x in _g(reps, "value", default=[])],
                               _g(p, "location"), "No cross-region replica"))
    geo = _g(p, "properties", "backup", "geoRedundantBackup")
    if geo:
        badges.append(_badge("Geo-redundant backup" if _is(geo, "Enabled") else "Backup: local only",
                             "ok" if _is(geo, "Enabled") else "info"))
    badges.append(_badge(f"SKU {_g(p, 'sku', 'name', default='?')}", "info"))
    ver = _g(p, "properties", "version")
    return _card(run, "Accepting" if run == "ok" else f"State: {state}", badges,
                 [f"MySQL {ver}"] if ver else [])

def ev_cosmos(r):
    a, err = _primary(r)
    if err:
        return err
    prov = _g(a, "properties", "provisioningState")
    locs = _g(a, "properties", "locations", default=[])
    run = "ok" if _is(prov, "Succeeded") else ("unknown" if prov is None else "bad")
    zr = all(l.get("isZoneRedundant") for l in locs) if locs else None
    badges = [_badge("Writable" if run == "ok" else f"State: {prov}", "ok" if run == "ok" else "bad"),
              _zone(zr), _public(_g(a, "properties", "publicNetworkAccess")),
              _replica([l.get("locationName") for l in locs], _g(a, "location"), "Single region")]
    if _g(a, "properties", "enableAutomaticFailover") is not None:
        on = _g(a, "properties", "enableAutomaticFailover")
        badges.append(_badge("Auto-failover on" if on else "Auto-failover off", "ok" if on else "info"))
    return _card(run, "Writable" if run == "ok" else f"State: {prov}", badges)


def ev_storage(r):
    a, err = _primary(r)
    if err:
        return err
    prov = _g(a, "properties", "provisioningState")
    avail = _g(a, "properties", "statusOfPrimary")
    run = "ok" if _is(prov, "Succeeded") and (avail is None or _is(avail, "available")) else (
        "unknown" if prov is None else "bad")
    sku = _g(a, "sku", "name", default="")
    geo = any(t in sku.upper() for t in ("GRS", "GZRS"))
    badges = [_badge("Available" if run == "ok" else f"State: {prov}/{avail}", "ok" if run == "ok" else "bad"),
              _zone("ZRS" in sku.upper() if sku else None),
              _public(_g(a, "properties", "publicNetworkAccess")),
              _badge("Geo-replicated (secondary region)" if geo else "No other-region copy",
                     "ok" if geo else "info", f"Redundancy {sku}"),
              _badge(f"SKU {sku or '?'}", "info")]
    return _card(run, "Available" if run == "ok" else f"State: {prov}", badges)


def ev_keyvault(r):
    v, err = _primary(r)
    if err:
        return err
    prov = _g(v, "properties", "provisioningState")
    run = "ok" if _is(prov, "Succeeded") else ("unknown" if prov is None else "bad")
    purge = _g(v, "properties", "enablePurgeProtection")
    badges = [_badge("Active" if run == "ok" else f"State: {prov}", "ok" if run == "ok" else "bad"),
              _public(_g(v, "properties", "publicNetworkAccess")),
              _badge("Zones: platform-managed", "info", "Key Vault is zone-resilient by platform design where zones exist"),
              _badge("Paired-region copy: platform-managed", "info"),
              _badge("Purge protection on" if purge else "Purge protection off", "ok" if purge else "warn")]
    return _card(run, "Secrets available" if run == "ok" else f"State: {prov}", badges)


def ev_acr(r):
    a, err = _primary(r)
    if err:
        return err
    prov = _g(a, "properties", "provisioningState")
    run = "ok" if _is(prov, "Succeeded") else ("unknown" if prov is None else "bad")
    badges = [_badge("Active" if run == "ok" else f"State: {prov}", "ok" if run == "ok" else "bad"),
              _zone(None if _g(a, "properties", "zoneRedundancy") is None
                    else _is(_g(a, "properties", "zoneRedundancy"), "Enabled")),
              _public(_g(a, "properties", "publicNetworkAccess"))]
    reps = r.get("replications")
    if _bad(reps):
        badges.append(_lookup_badge("Geo-replication", reps))
    else:
        badges.append(_replica([x.get("location") for x in _g(reps, "value", default=[])],
                               _g(a, "location"), "No geo-replication"))
    badges.append(_badge(f"SKU {_g(a, 'sku', 'name', default='?')}", "info"))
    return _card(run, "Serving images" if run == "ok" else f"State: {prov}", badges)


def ev_redis(r):
    a, err = _primary(r)
    if err:
        return err
    state = _g(a, "properties", "resourceState")
    run = "ok" if _is(state, "Running") else ("unknown" if state is None else "bad")
    zones = a.get("zones") or []
    ha = _g(a, "properties", "highAvailability")
    badges = [_badge("Active" if run == "ok" else f"State: {state}", "ok" if run == "ok" else "bad")]
    if zones:
        badges.append(_zone(len(zones) > 1))
    elif ha is not None:
        badges.append(_badge("HA enabled" if _is(ha, "Enabled") else "HA disabled",
                             "ok" if _is(ha, "Enabled") else "warn"))
    else:
        badges.append(_badge("Zones: unknown", "unknown"))
    badges.append(_public(_g(a, "properties", "publicNetworkAccess")))
    badges.append(_badge("No other-region copy", "info"))
    badges.append(_badge(f"SKU {_g(a, 'sku', 'name', default='?')}", "info"))
    return _card(run, "Holding carts" if run == "ok" else f"State: {state}", badges)


def ev_logs(r):
    w, err = _primary(r)
    if err:
        return err
    prov = _g(w, "properties", "provisioningState")
    run = "ok" if _is(prov, "Succeeded") else ("unknown" if prov is None else "bad")
    badges = [_badge("Active" if run == "ok" else f"State: {prov}", "ok" if run == "ok" else "bad"),
              _public(_g(w, "properties", "publicNetworkAccessForIngestion"), "Ingestion public"),
              _badge(f"Retention {_g(w, 'properties', 'retentionInDays', default='?')}d", "info")]
    return _card(run, "Collecting" if run == "ok" else f"State: {prov}", badges)


def ev_network(r):
    v, err = _primary(r, "vnet")
    if err:
        return err
    prov = _g(v, "properties", "provisioningState")
    run = "ok" if _is(prov, "Succeeded") else ("unknown" if prov is None else "bad")
    badges = [_badge("Active" if run == "ok" else f"State: {prov}", "ok" if run == "ok" else "bad")]
    pes = r.get("pes")
    if _bad(pes):
        badges.append(_lookup_badge("Private endpoints", pes))
    else:
        items = _g(pes, "value", default=[])

        def approved(pe):
            conns = (_g(pe, "properties", "privateLinkServiceConnections", default=[]) +
                     _g(pe, "properties", "manualPrivateLinkServiceConnections", default=[]))
            return bool(conns) and all(
                _is(_g(c, "properties", "privateLinkServiceConnectionState", "status"), "Approved") for c in conns)
        ok = sum(1 for p in items if approved(p))
        badges.append(_badge(f"{ok}/{len(items)} private endpoints approved", "ok" if ok == len(items) else "warn"))
    prefixes = _g(v, "properties", "addressSpace", "addressPrefixes", default=[])
    return _card(run, "Private network up" if run == "ok" else f"State: {prov}", badges,
                 ["Address space " + ", ".join(prefixes)] if prefixes else [])


def _missing(x):
    return _bad(x) and str(x) == "resource not found"


def _off(status, fact, badges=None):
    return {"state": "off", "status": status, "badges": badges or [_badge("Optional", "info")], "facts": [fact]}


def _first(listing):
    """First item of an ARM list response, None when empty/missing, or the LookupFailure."""
    if _bad(listing):
        return None if _missing(listing) else listing
    items = _g(listing, "value", default=[])
    return items[0] if items else None


def ev_foundry(r):
    a, err = _primary(r)
    if err:
        return err
    prov = _g(a, "properties", "provisioningState")
    run = "ok" if _is(prov, "Succeeded") else ("unknown" if prov is None else "bad")
    badges = [_badge("Active" if run == "ok" else f"State: {prov}", "ok" if run == "ok" else "bad"),
              _public(_g(a, "properties", "publicNetworkAccess"))]
    conns = _g(a, "properties", "privateEndpointConnections", default=[])
    if not conns:
        badges.append(_badge("No private endpoint", "warn"))
    elif all(_is(_g(c, "properties", "privateLinkServiceConnectionState", "status"), "Approved") for c in conns):
        badges.append(_badge("Private endpoint approved", "ok"))
    else:
        badges.append(_badge("Private endpoint not approved", "warn"))
    nsg = r.get("nsg")
    if _missing(nsg):
        badges.append(_badge("No agent subnet NSG", "info"))
    elif _bad(nsg):
        badges.append(_lookup_badge("Agent NSG", nsg))
    else:
        badges.append(_badge("Agent subnet NSG present", "ok"))
    badges.append(_badge("No other-region copy", "info"))
    badges.append(_badge(f"SKU {_g(a, 'sku', 'name', default='?')}", "info"))
    return _card(run, "Account ready" if run == "ok" else f"State: {prov}", badges)


def ev_foundry_model(r):
    d = _first(r.get("main"))
    if isinstance(d, LookupFailure):
        return _card("unknown", "Lookup failed", [_badge(str(d), "unknown")])
    if d is None:
        return _off("Not deployed", "No model deployment on the account yet")
    prov = _g(d, "properties", "provisioningState")
    run = "ok" if _is(prov, "Succeeded") else ("unknown" if prov is None else "bad")
    m = _g(d, "properties", "model", default={})
    badges = [_badge("Active" if run == "ok" else f"State: {prov}", "ok" if run == "ok" else "bad"),
              _badge(f"{m.get('name', '?')} {m.get('version', '')}".strip(), "info"),
              _badge(f"{_g(d, 'sku', 'name', default='?')} cap {_g(d, 'sku', 'capacity', default='?')}", "info"),
              _badge("Global routing (no zone setting)", "info")]
    return _card(run, "Model deployed" if run == "ok" else f"State: {prov}", badges, [d.get("name", "")])


def ev_foundry_project(r):
    p = _first(r.get("main"))
    if isinstance(p, LookupFailure):
        return _card("unknown", "Lookup failed", [_badge(str(p), "unknown")])
    if p is None:
        return _off("Not deployed", "No Foundry project in this deployment (partial)")
    prov = _g(p, "properties", "provisioningState")
    run = "ok" if _is(prov, "Succeeded") else ("unknown" if prov is None else "bad")
    badges = [_badge("Active" if run == "ok" else f"State: {prov}", "ok" if run == "ok" else "bad"),
              _badge("No other-region copy", "info")]
    return _card(run, "Project ready" if run == "ok" else f"State: {prov}", badges,
                 ["Support agent is a data-plane object: not queried (support disabled)"])


def ev_vm(r):
    v = r.get("main")
    if _missing(v):
        return _off("Not deployed (optional)", "VM tier is off by default (vm_workloads = {})")
    if _bad(v):
        return _card("unknown", "Lookup failed", [_badge(str(v), "unknown")])
    codes = [s.get("code", "") for s in _g(v, "properties", "instanceView", "statuses", default=[])]
    power = next((c.split("/", 1)[1] for c in codes if c.startswith("PowerState/")), None)
    size = _g(v, "properties", "hardwareProfile", "vmSize", default="?")
    if power is not None and not _is(power, "running"):
        return _off(f"Stopped ({power})", "VM is deallocated/stopped; this is not a failure",
                    [_badge(f"State: {power}", "info"), _badge(f"Size {size}", "info")])
    run = "ok" if power else "unknown"
    zones = v.get("zones") or []
    badges = [_badge("Active" if run == "ok" else "Power state: unknown", "ok" if run == "ok" else "unknown"),
              _zone(len(zones) > 1) if zones else _badge("Single instance, no zone", "warn"),
              _badge("No other-region copy (see ASR)", "info"), _badge(f"Size {size}", "info")]
    return _card(run, "Running" if run == "ok" else "Power state unknown", badges)


# ---------------------------------------------------------------- catalog

def _plan_follow(key="main"):
    def follow(r):
        s = r.get(key)
        sid = _g(s, "properties", "serverFarmId") if not _bad(s) else None
        return {"plan": (sid + "?api-version=2023-12-01")} if sid else {}
    return follow


def _env_follow(r):
    a = r.get("main")
    eid = _g(a, "properties", "environmentId") if not _bad(a) else None
    return {"env": (eid + "?api-version=2024-03-01")} if eid else {}


COMPONENTS = [
    {"id": "users", "title": "Shoppers", "subtitle": "RETAIL CUSTOMERS", "icon": "user", "static": True},
    {"id": "frontdoor", "title": "Front Door", "subtitle": "EDGE / WAF", "icon": "globe", "eval": ev_frontdoor,
     "requests": {"main": BASE + "Microsoft.Cdn/profiles/{p}-edge?api-version=2024-02-01",
                  "waf": BASE + "Microsoft.Network/frontdoorWebApplicationFirewallPolicies/{p}waf?api-version=2024-02-01",
                  "origins": BASE + "Microsoft.Cdn/profiles/{p}-edge/originGroups/web/origins?api-version=2024-02-01"}},
    {"id": "web", "title": "App Service", "subtitle": "STOREFRONT / WEB", "icon": "app", "eval": ev_web,
     "requests": {"main": BASE + "Microsoft.Web/sites/{p}-web?api-version=2023-12-01"}, "follow": _plan_follow()},
    {"id": "aks", "title": "AKS orders", "subtitle": "{region} / ORDERS API", "icon": "cube", "eval": ev_aks,
     "requests": {"main": BASE + "Microsoft.ContainerService/managedClusters/{p}-aks?api-version=2024-05-01"}},
    {"id": "payment", "title": "Payment", "subtitle": "CONTAINER APPS", "icon": "box", "eval": ev_aca,
     "requests": {"main": BASE + "Microsoft.App/containerApps/{p}-payment?api-version=2024-03-01"},
     "follow": _env_follow},
    {"id": "profile", "title": "Profile", "subtitle": "CONTAINER APPS", "icon": "box", "eval": ev_aca,
     "requests": {"main": BASE + "Microsoft.App/containerApps/{p}-profile?api-version=2024-03-01"},
     "follow": _env_follow},
    {"id": "keyvault", "title": "Key Vault", "subtitle": "SECRETS", "icon": "key", "eval": ev_keyvault,
     "requests": {"main": BASE + "Microsoft.KeyVault/vaults/{p}-vault?api-version=2023-07-01"}},
    {"id": "acr", "title": "Container Registry", "subtitle": "IMAGES", "icon": "stack", "eval": ev_acr,
     "requests": {"main": BASE + "Microsoft.ContainerRegistry/registries/{p}acr?api-version=2023-07-01",
                  "replications": BASE + "Microsoft.ContainerRegistry/registries/{p}acr/replications?api-version=2023-07-01"}},
    {"id": "sql", "title": "Azure SQL", "subtitle": "ORDERS DB", "icon": "db", "eval": ev_sql,
     "requests": {"server": BASE + "Microsoft.Sql/servers/{p}-sql?api-version=2023-08-01",
                  "db": BASE + "Microsoft.Sql/servers/{p}-sql/databases/orders?api-version=2023-08-01",
                  "links": BASE + "Microsoft.Sql/servers/{p}-sql/databases/orders/replicationLinks?api-version=2023-08-01",
                  "failover": BASE + "Microsoft.Sql/servers/{p}-sql/failoverGroups?api-version=2023-08-01"}},
    {"id": "postgres", "title": "PostgreSQL", "subtitle": "PROFILES DB", "icon": "db", "eval": ev_postgres,
     "requests": {"main": BASE + "Microsoft.DBforPostgreSQL/flexibleServers/{p}-profiles?api-version=2024-08-01",
                  "replicas": BASE + "Microsoft.DBforPostgreSQL/flexibleServers/{p}-profiles/replicas?api-version=2024-08-01"}},
    {"id": "mysql", "title": "MySQL", "subtitle": "HISTORY DB", "icon": "db", "eval": ev_mysql,
     "requests": {"main": BASE + "Microsoft.DBforMySQL/flexibleServers/{p}-history?api-version=2023-12-30",
                  "replicas": BASE + "Microsoft.DBforMySQL/flexibleServers/{p}-history/replicas?api-version=2023-12-30"}},
    {"id": "cosmos", "title": "Cosmos DB", "subtitle": "CATALOG", "icon": "db", "eval": ev_cosmos,
     "requests": {"main": BASE + "Microsoft.DocumentDB/databaseAccounts/{p}-catalog?api-version=2024-05-15"}},
    {"id": "servicebus", "title": "Service Bus", "subtitle": "ORDER EVENTS", "icon": "bus", "eval": ev_servicebus,
     "requests": {"main": BASE + "Microsoft.ServiceBus/namespaces/{p}-bus?api-version=2024-01-01"}},
    {"id": "functions", "title": "Functions",     "subtitle": "OUTBOX RELAY / WORKER", "icon": "bolt", "eval": ev_functions,
         "requests": {"main": BASE + "Microsoft.Web/sites/{p}-fulfillment?api-version=2023-12-01"},
         "follow": _plan_follow()},
        {"id": "history", "title": "History API", "subtitle": "APP SERVICE / BFF-ONLY", "icon": "app", "eval": ev_history,
         "requests": {"main": BASE + "Microsoft.Web/sites/{p}-history?api-version=2023-12-01",
                      "auth": BASE + "Microsoft.Web/sites/{p}-history/config/authsettingsV2?api-version=2023-12-01"},
         "follow": _plan_follow()},
    {"id": "redis", "title": "Redis", "subtitle": "CART CACHE", "icon": "bolt", "eval": ev_redis,
     "requests": {"main": BASE + "Microsoft.Cache/redisEnterprise/{p}-cart?api-version=2024-10-01"}},
    {"id": "storage", "title": "Storage", "subtitle": "FUNCTION STATE", "icon": "stack", "eval": ev_storage,
     "requests": {"main": BASE + "Microsoft.Storage/storageAccounts/{p}func?api-version=2023-05-01"}},
    {"id": "logs", "title": "Log Analytics", "subtitle": "TELEMETRY", "icon": "stack", "eval": ev_logs,
     "requests": {"main": BASE + "Microsoft.OperationalInsights/workspaces/{p}-logs?api-version=2023-09-01"}},
    {"id": "network", "title": "VNet + Private Endpoints", "subtitle": "PRIVATE NETWORK", "icon": "shield",
     "eval": ev_network,
     "requests": {"vnet": BASE + "Microsoft.Network/virtualNetworks/{p}-vnet?api-version=2024-01-01",
                  "pes": BASE + "Microsoft.Network/privateEndpoints?api-version=2024-01-01"}},
    {"id": "foundry", "title": "Foundry", "subtitle": "AI ACCOUNT", "icon": "foundry", "eval": ev_foundry,
     "requests": {"main": BASE + "Microsoft.CognitiveServices/accounts/{p}-foundry?api-version=2025-06-01",
                  "nsg": BASE + "Microsoft.Network/networkSecurityGroups/{p}-foundry-agent-nsg?api-version=2024-01-01"}},
    {"id": "fmodel", "title": "GPT-5.1 deployment", "subtitle": "FOUNDRY MODEL", "icon": "foundry-models",
     "eval": ev_foundry_model,
     "requests": {"main": BASE + "Microsoft.CognitiveServices/accounts/{p}-foundry/deployments?api-version=2025-06-01"}},
    {"id": "fproject", "title": "Foundry project", "subtitle": "SUPPORT AGENT", "icon": "foundry-project",
     "eval": ev_foundry_project,
     "requests": {"main": BASE + "Microsoft.CognitiveServices/accounts/{p}-foundry/projects?api-version=2025-06-01"}},
    {"id": "lyweb", "title": "Loyalty web VM", "subtitle": "WINDOWS / IIS / .NET", "icon": "vm", "eval": ev_vm,
     "requests": {"main": BASE + "Microsoft.Compute/virtualMachines/{p}-lyw0?$expand=instanceView&api-version=2024-07-01"}},
    {"id": "lysql", "title": "Loyalty SQL VM", "subtitle": "SQL SERVER 2022", "icon": "vm", "eval": ev_vm,
     "requests": {"main": BASE + "Microsoft.Compute/virtualMachines/{p}-lysql?$expand=instanceView&api-version=2024-07-01"}},
    {"id": "wmsapp", "title": "WMS app VM", "subtitle": "LINUX / API", "icon": "vm", "eval": ev_vm,
     "requests": {"main": BASE + "Microsoft.Compute/virtualMachines/{p}-wmsapp?$expand=instanceView&api-version=2024-07-01"}},
    {"id": "wmsdb", "title": "WMS PostgreSQL VM", "subtitle": "LINUX / POSTGRESQL", "icon": "vm", "eval": ev_vm,
     "requests": {"main": BASE + "Microsoft.Compute/virtualMachines/{p}-wmsdb?$expand=instanceView&api-version=2024-07-01"}},
]

EDGES = [    ("users", "frontdoor", "HTTPS"), ("frontdoor", "web", "HTTPS"),
    ("web", "aks", "orders"), ("web", "payment", "payment"), ("web", "profile", "profile"),
    ("web", "cosmos", "catalog"), ("web", "redis", "cart"),
    ("aks", "sql", "orders"), ("profile", "postgres", "profiles"),
    ("payment", "keyvault", "secrets"), ("aks", "acr", "image pull"),
    ("aks", "servicebus", "events"), ("servicebus", "functions", "queue"),
    ("functions", "storage", "state"),
    ("web", "history", "history (BFF)"), ("history", "mysql", "history rows"),
    ("mysql", "network", "private link"), ("foundry", "network", "private link"),
    ("web", "foundry", "support (off)"), ("foundry", "fmodel", "model"), ("foundry", "fproject", "project"),
    ("servicebus", "lyweb", "loyalty-events"), ("lyweb", "lysql", "points"), ("frontdoor", "lyweb", "private link"),
    ("acr", "wmsapp", "image pull"), ("wmsapp", "wmsdb", "5432"),
    
     ("mysql", "logs", "diagnostics"), ("functions", "sql", "outbox"),
]

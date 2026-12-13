"""DR counterpart discovery and serving-region derivation (read-only ARM GETs only)."""
from azure_client import LookupFailure
from components import _bad, _g, _is, _missing, _region

# id -> (tier, RPO, RTO); from docs/dr/dr-plan.md (branch prwani-dr-plan-and-drill-sop)
TIERS = {
    "web": (1, "stateless", "<= 15 min"), "aks": (1, "stateless", "<= 15 min"),
    "payment": (1, "stateless", "<= 15 min"), "sql": (1, "<= 5 s", "<= 15 min"),
    "cosmos": (1, "seconds", "<= 15 min"), "redis": (1, "loss accepted", "<= 15 min"),
    "acr": (1, "n/a", "<= 15 min"), "frontdoor": (1, "n/a", "< 2 min"),
    "wmsapp": (1, "<= 5 s", "<= 15 min"), "wmsdb": (1, "<= 5 s", "<= 15 min"),
    "profile": (2, "<= 5 min", "<= 4 h"), "postgres": (2, "<= 5 min", "<= 4 h"),
    "history": (2, "none (reload)", "<= 4 h"), "mysql": (2, "none (reload)", "<= 4 h"),
    "servicebus": (2, "0 via SQL outbox", "<= 4 h"), "functions": (2, "0 via SQL outbox", "<= 4 h"),
    "lyweb": (2, "<= 15 min", "<= 4-8 h"), "lysql": (2, "<= 15 min", "<= 4-8 h"),
    "foundry": (3, "none", "<= 8 h"), "fmodel": (3, "none", "<= 8 h"), "fproject": (3, "none", "<= 8 h"),
}

SITES, VMS = "microsoft.web/sites", "microsoft.compute/virtualmachines"
MATCH = {  # id -> (resource type, name fragment or None, name fragments to exclude)
    "web": (SITES, None, ("fulfil", "history")), "history": (SITES, "history", ()),
    "functions": (SITES, "fulfil", ()),
    "aks": ("microsoft.containerservice/managedclusters", None, ()),
    "payment": ("microsoft.app/containerapps", "payment", ()),
    "profile": ("microsoft.app/containerapps", "profile", ()),
    "sql": ("microsoft.sql/servers", None, ()), "postgres": ("microsoft.dbforpostgresql/flexibleservers", None, ()),
    "mysql": ("microsoft.dbformysql/flexibleservers", None, ()),
    "redis": ("microsoft.cache/redisenterprise", None, ()),
    "servicebus": ("microsoft.servicebus/namespaces", None, ()),
    "keyvault": ("microsoft.keyvault/vaults", None, ()),
    "foundry": ("microsoft.cognitiveservices/accounts", None, ()),
    "lyweb": (VMS, "lyw", ()), "lysql": (VMS, "lysql", ()),
    "wmsapp": (VMS, "wmsapp", ()), "wmsdb": (VMS, "wmsstandby", ()),
}
DR_PLAN = set(MATCH) | {"cosmos", "acr", "frontdoor"}
DETAIL_API = {SITES: "2023-12-01", VMS: "2024-07-01", "microsoft.dbforpostgresql/flexibleservers": "2024-08-01",
              "microsoft.dbformysql/flexibleservers": "2023-12-30"}


def _try(reader, sub, path):
    try:
        return reader.get(sub, path)
    except LookupFailure as exc:
        return exc


def fetch_context(reader, dep, io_pool):
    """Read the DR resource group, its resources, the ASR vault and a few state details."""
    sub, p = dep["subscription"], dep["prefix"]
    rg = f"{p}-dr-rg"
    futs = {
        "rg": io_pool.submit(_try, reader, sub, f"/subscriptions/{sub}/resourcegroups/{rg}?api-version=2021-04-01"),
        "resources": io_pool.submit(_try, reader, sub,
                                    f"/subscriptions/{sub}/resourceGroups/{rg}/resources?api-version=2021-04-01"),
        "asr": io_pool.submit(_try, reader, sub, f"/subscriptions/{sub}/resourceGroups/{rg}/providers/"
                              f"Microsoft.RecoveryServices/vaults/{p}-asr-rsv?api-version=2024-10-01"),
    }
    ctx = {k: f.result() for k, f in futs.items()}
    ctx["planned_region"] = dep.get("drRegion", "norwayeast")
    res = ctx["resources"]
    items = [] if _bad(res) else _g(res, "value", default=[])
    ctx["items"] = [{"id": i.get("id", ""), "name": (i.get("name") or "").lower(),
                     "type": (i.get("type") or "").lower(), "location": i.get("location")} for i in items]
    detail = {}
    for it in ctx["items"]:
        api = DETAIL_API.get(it["type"])
        if api:
            q = "?$expand=instanceView&" if it["type"] == VMS else "?"
            detail[it["id"]] = io_pool.submit(_try, reader, sub, it["id"] + q + "api-version=" + api)
    ctx["details"] = {k: f.result() for k, f in detail.items()}
    return ctx


def summarize(ctx, dep):
    rg = ctx["rg"]
    exists = not _bad(rg)
    err = _bad(rg) and not _missing(rg)
    asr = ctx["asr"]
    return {"deployed": exists, "lookupFailed": err,
            "region": _region(rg.get("location")) if exists else _region(ctx["planned_region"]),
            "regionLive": exists,
            "rg": "lookup failed" if err else ("present" if exists else "not deployed"),
            "asr": "lookup failed" if _bad(asr) and not _missing(asr) else (
                _g(asr, "properties", "provisioningState", default="present") if not _bad(asr) else "not deployed")}


def _match(cid, ctx):
    rtype, frag, excl = MATCH[cid]
    for it in ctx["items"]:
        if it["type"] == rtype and (frag is None or frag in it["name"]) and not any(e in it["name"] for e in excl):
            return it
    return None


def _view(deployed, state, text, region=None, running=False, serving=None, why=None):
    return {"deployed": deployed, "state": state, "text": text, "region": region, "running": running,
            "serving": serving, "why": why}


def _generic(cid, ctx):
    it = _match(cid, ctx)
    if it is None:
        return _view(False, "off", "Not deployed")
    d = ctx["details"].get(it["id"])
    region = _region(it["location"])
    if d is not None and _bad(d):
        return _view(True, "unknown", "Deployed, state lookup failed", region)
    if it["type"] == SITES and d is not None:
        st = _g(d, "properties", "state")
        run = _is(st, "Running")
        return _view(True, "healthy", "Running" if run else f"Standby ({st})", region, run)
    if it["type"] == VMS and d is not None:
        codes = [s.get("code", "") for s in _g(d, "properties", "instanceView", "statuses", default=[])]
        power = next((c.split("/", 1)[1] for c in codes if c.startswith("PowerState/")), None)
        run = _is(power, "running")
        return _view(True, "healthy" if power else "unknown", "Running" if run else f"Standby ({power or '?'})",
                     region, run)
    prov = _g(d, "properties", "provisioningState") if d is not None else None
    ok = prov is None or _is(prov, "Succeeded")
    return _view(True, "healthy" if ok else "degraded", "Deployed" if ok else f"State: {prov}", region)


def _sql(r, ctx):
    fgs, links = r.get("failover"), r.get("links")
    fg = None if _bad(fgs) else next(iter(_g(fgs, "value", default=[])), None)
    if fg:
        role = _g(fg, "properties", "replicationRole")
        rs = _g(fg, "properties", "replicationState")
        parts = [ps.get("location") or "" for ps in _g(fg, "properties", "partnerServers", default=[])]
        dr_role = _is(role, "Secondary")
        return _view(True, "healthy", f"Failover group, {rs or 'replication n/a'}", _region(parts[0]) if parts else None,
                     True, dr_role, f"Failover group role of the primary server: {role}")
    lk = [] if _bad(links) else _g(links, "value", default=[])
    if lk:
        return _view(True, "degraded", "Geo-replica, no failover group", _region(_g(lk[0], "properties", "partnerLocation")),
                     True, None)
    v = _generic("sql", ctx)
    if v["deployed"]:
        v.update(state="degraded", text="Secondary server, no failover group")
    return v


def _cosmos(r):
    a = r.get("main")
    if _bad(a):
        return _view(False, "unknown", "Lookup failed")
    home = _region(_g(a, "location"))
    locs = [_region(l.get("locationName")) for l in _g(a, "properties", "locations", default=[])]
    others = [x for x in locs if x and x != home]
    if not others:
        return _view(False, "off", "Not deployed")
    writes = [_region(l.get("locationName")) for l in _g(a, "properties", "writeLocations", default=[])]
    wr = writes[0] if writes else None
    return _view(True, "healthy", "Secondary region " + ", ".join(sorted(others)), others[0], True,
                 None if wr is None else wr != home, f"Write region: {wr}")


def _frontdoor(r):
    o = r.get("origins")
    if o is None or (_bad(o) and not _missing(o)):
        return _view(False, "unknown", "Lookup failed")
    items = [] if _bad(o) else _g(o, "value", default=[])
    dr = next((i for i in items if i.get("name") == "web-dr"), None)
    if dr is None:
        return _view(False, "off", "Not deployed")
    prim = [i for i in items if i is not dr]
    on = lambda i: _is(_g(i, "properties", "enabledState"), "Enabled")
    dr_on = on(dr)
    prim_on = [i for i in prim if on(i)]
    dp = _g(dr, "properties", "priority", default=2)
    pp = min([_g(i, "properties", "priority", default=1) for i in prim_on], default=99)
    serving = dr_on and (not prim_on or dp < pp)
    return _view(True, "healthy" if dr_on else "degraded", "DR origin " + ("enabled" if dr_on else "disabled"),
                 None, dr_on, serving, f"DR origin priority {dp}, primary {pp if prim_on else 'disabled'}")


def _acr(r):
    reps = r.get("replications")
    if _bad(reps):
        return _view(False, "unknown", "Lookup failed")
    home = _region(_g(r.get("main"), "location")) if not _bad(r.get("main")) else ""
    others = [_region(x.get("location")) for x in _g(reps, "value", default=[]) if _region(x.get("location")) != home]
    if not others:
        return _view(False, "off", "Not deployed")
    return _view(True, "healthy", "Geo-replica " + ", ".join(others), others[0], True)


def _postgres(r, ctx):
    reps = r.get("replicas")
    home = _region(_g(r.get("main"), "location")) if not _bad(r.get("main")) else ""
    lst = [] if _bad(reps) else [x for x in _g(reps, "value", default=[]) if _region(x.get("location")) != home]
    if lst:
        return _view(True, "healthy", "Cross-region replica", _region(lst[0].get("location")), True, False,
                     "Replica still replicating")
    it = _match("postgres", ctx)
    if it is None:
        return _view(False, "off", "Not deployed")
    d = ctx["details"].get(it["id"])
    role = None if d is None or _bad(d) else _g(d, "properties", "replicationRole")
    promoted = role is not None and not _is(role, "AsyncReplica", "GeoAsyncReplica")
    return _view(True, "healthy", "Promoted (standalone)" if promoted else "Server present", _region(it["location"]),
                 True, True if promoted else None, f"Replication role {role}")


def dr_view(cid, r, ctx):
    """DR counterpart of one primary component, or None when no DR counterpart is planned."""
    if cid not in DR_PLAN:
        return None
    if _bad(ctx["rg"]) and not _missing(ctx["rg"]) and cid not in ("cosmos", "acr", "frontdoor", "sql", "postgres"):
        return _view(False, "unknown", "DR lookup failed")
    if cid == "sql":
        return _sql(r, ctx)
    if cid == "cosmos":
        return _cosmos(r)
    if cid == "frontdoor":
        return _frontdoor(r)
    if cid == "acr":
        return _acr(r)
    if cid == "postgres":
        return _postgres(r, ctx)
    return _generic(cid, ctx)


def _s(region, why, determinable):
    return {"region": region, "why": why, "determinable": determinable}


DEFAULT_WHY = "Default: primary (serving region is not determinable from read-only state)"


def serving_of(card, dr):
    """Which region currently serves this component: primary, dr or none (not deployed / unknown)."""
    st = card["state"]
    if dr and dr.get("serving") is True:
        return _s("dr", dr.get("why") or "DR copy is active", True)
    if st == "off":
        if dr and dr.get("running"):
            return _s("dr", "Primary stopped; DR copy running", True)
        return _s("none", "Not deployed or stopped", True)
    if st == "unknown":
        return _s("none", "Lookup failed; serving region unknown", False)
    if dr is None or not dr.get("deployed"):
        return _s("primary", "Only the primary region exists for this component", True)
    if dr.get("serving") is False:
        return _s("primary", dr.get("why") or "Primary is active", True)
    return _s("primary", DEFAULT_WHY, False)


def tier_summary(cards, dr_region):
    tiers = {}
    for n in (1, 2, 3):
        regs = {c["serving"]["region"] for c in cards if c.get("tier") and c["tier"]["n"] == n
                and c["serving"]["determinable"] and c["serving"]["region"] in ("primary", "dr")}
        tiers[str(n)] = "primary" if not regs else ("split" if len(regs) > 1 else regs.pop())
    moved = [f"Tier {n}: {'split between regions' if v == 'split' else 'serving from DR'}"
             for n, v in tiers.items() if v != "primary"]
    overall = "primary" if not moved else ("dr" if all(v in ("dr",) for v in tiers.values() if v != "primary")
                                           and "split" not in tiers.values() else "split")
    banner = ("DR drill / failover in progress. " + "; ".join(moved) + f" ({dr_region})") if moved else None
    return {"tiers": tiers, "overall": overall, "banner": banner}

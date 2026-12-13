"""Pure metrics over the event log: availability, latency, order integrity and recovery time."""
import math
from collections import Counter, defaultdict

COUNTED = {"ok", "fail"}


def percentile(values, pct):
    """Nearest-rank percentile; None for an empty sample."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(pct / 100 * len(ordered)))
    return ordered[rank - 1]


def _latency(events):
    values = [e["latency_ms"] for e in events if e["status"] == "ok" and e.get("latency_ms") is not None]
    return {f"p{p}": percentile(values, p) for p in (50, 95, 99)} | {"max": max(values) if values else None}


def _slice(events):
    counted = [e for e in events if e["status"] in COUNTED]
    failures = [e for e in counted if e["status"] == "fail"]
    total = len(counted)
    return {
        "actions": total,
        "ok": total - len(failures),
        "failed": len(failures),
        "degraded": sum(1 for e in events if e["status"] == "degraded"),
        "skipped": sum(1 for e in events if e["status"] == "skipped"),
        "availability_pct": round(100 * (total - len(failures)) / total, 3) if total else None,
        "error_rate_pct": round(100 * len(failures) / total, 3) if total else None,
        "latency_ms": _latency(counted),
        "error_classes": dict(Counter(e.get("error_class") or "unknown" for e in failures)),
    }


def find_incidents(events, recover_after_ok=3, min_failures=3):
    """Incident = >= min_failures failures in a healthy->unhealthy transition; it ends at the first of
    recover_after_ok consecutive successes. Time-to-recover runs from the first failure to that first success."""
    counted = sorted((e for e in events if e["status"] in COUNTED), key=lambda e: e["epoch"])
    incidents, current, streak = [], None, []
    for event in counted:
        if event["status"] == "fail":
            streak = []
            if current is None:
                current = {"start": event["epoch"], "phase": event["phase"], "failures": 0, "classes": Counter()}
            current["failures"] += 1
            current["classes"][event.get("error_class") or "unknown"] += 1
            current["last_failure"] = event["epoch"]
        elif current is not None:
            streak.append(event)
            if len(streak) >= recover_after_ok:
                current["end"] = streak[0]["epoch"]
                incidents.append(current)
                current, streak = None, []
    if current is not None:
        current["end"] = None
        incidents.append(current)
    result = []
    for item in incidents:
        if item["failures"] < min_failures:
            continue
        result.append({"start_epoch": item["start"], "end_epoch": item["end"], "phase_at_start": item["phase"],
                       "failures": item["failures"], "error_classes": dict(item["classes"]),
                       "time_to_recover_s": None if item["end"] is None else round(item["end"] - item["start"], 3),
                       "recovered": item["end"] is not None})
    return result


def _first_failure_recovery(events):
    ordered = sorted((e for e in events if e["status"] in COUNTED), key=lambda e: e["epoch"])
    first_fail = next((e for e in ordered if e["status"] == "fail"), None)
    if not first_fail:
        return {"first_failure_epoch": None, "first_success_after_epoch": None, "time_to_first_success_s": None}
    after = next((e for e in ordered if e["epoch"] > first_fail["epoch"] and e["status"] == "ok"), None)
    return {"first_failure_epoch": first_fail["epoch"],
            "first_success_after_epoch": after["epoch"] if after else None,
            "time_to_first_success_s": round(after["epoch"] - first_fail["epoch"], 3) if after else None}


def order_integrity(events, phase=None):
    """Compare what the client was told (acks) with what each user's last server read-back contains."""
    intents, acks, confirmed, declined = {}, defaultdict(set), set(), set()
    ack_epoch, user_of = {}, {}
    reconciles = {}
    run_start = min((e["epoch"] for e in events), default=0)
    for event in events:
        key, oid = event.get("checkout_key"), event.get("order_id")
        if event["action"] == "checkout_intent":
            if phase and event["phase"] != phase:
                continue
            intents.setdefault(key, event)
            user_of[key] = event["user"]
        elif event["action"] in ("checkout", "checkout_retry") and event["status"] == "ok" and key and oid:
            acks[key].add(oid)
            ack_epoch.setdefault(oid, event["epoch"])
            user_of.setdefault(key, event["user"])
            if event.get("order_status") == "payment_declined":
                declined.add(key)
        elif event["action"] == "order_confirm" and event["status"] == "ok" and oid:
            confirmed.add(oid)
        elif event["action"] == "reconcile" and event.get("complete"):
            reconciles[event["user"]] = event
    # an intent with expect_decline never produces a fulfilled order
    declining = {k for k, e in intents.items() if e.get("decline")}
    server_ids, server_by_key = defaultdict(set), defaultdict(list)
    for user, rec in reconciles.items():
        for order in rec.get("server_orders", []):
            server_ids[user].add(order["id"])
            if order.get("idem_key"):
                server_by_key[order["idem_key"]].append(order)
            if order.get("status") == "fulfilled":
                confirmed.add(order["id"])
    placed = [k for k in intents if k not in declining]
    acked = [k for k in placed if acks.get(k) or server_by_key.get(k)]
    lost, unresolved, duplicates, late = [], [], [], []
    for key in intents:
        user = user_of.get(key)
        ids = set(acks.get(key, set())) | {o["id"] for o in server_by_key.get(key, [])}
        if len(ids) > 1 or len(server_by_key.get(key, [])) > 1:
            duplicates.append({"checkout_key": key, "order_ids": sorted(ids)})
        rec = reconciles.get(user)
        if rec is None:
            continue
        for oid in acks.get(key, ()):
            if oid not in server_ids[user] and rec["epoch"] >= ack_epoch.get(oid, 0):
                lost.append({"checkout_key": key, "order_id": oid, "ack_epoch": ack_epoch.get(oid)})
        if not acks.get(key) and server_by_key.get(key):
            late.append({"checkout_key": key, "order_id": server_by_key[key][0]["id"]})
        elif not acks.get(key) and key not in server_by_key:
            unresolved.append({"checkout_key": key})
    unattributed = [o["id"] for rec in reconciles.values() for o in rec.get("server_orders", [])
                    if o.get("idem_key") not in intents and (o.get("created") or 0) >= run_start] if not phase else []
    confirmed_ok = sum(1 for k in placed if (acks.get(k, set()) | {o["id"] for o in server_by_key.get(k, [])}) & confirmed)
    lost_epochs = [x["ack_epoch"] for x in lost if x["ack_epoch"]]
    return {
        "orders_placed": len(placed),
        "orders_acknowledged": len(acked),
        "orders_confirmed_fulfilled": confirmed_ok,
        "orders_declined_expected": len(declined | (declining & set(acks))),
        "orders_lost": len(lost),
        "orders_unresolved_after_retry": len(unresolved),
        "orders_resolved_late": len(late),
        "duplicate_orders": len(duplicates),
        "unattributed_server_orders": len(unattributed),
        "lost_ack_window_s": round(max(lost_epochs) - min(lost_epochs), 3) if lost_epochs else 0,
        "reconciled_users": sorted(reconciles),
        "reconciliation_complete": bool(reconciles),
        "details": {"lost": lost, "unresolved": unresolved, "duplicates": duplicates, "late": late},
    }


def summarize(events, recover_after_ok=3, min_failures=3):
    events = sorted(events, key=lambda e: e["epoch"])
    by_phase, by_action = defaultdict(list), defaultdict(list)
    for event in events:
        by_phase[event["phase"]].append(event)
        by_action[event["action"]].append(event)
    phases = {}
    for phase, items in by_phase.items():
        phases[phase] = _slice(items) | _first_failure_recovery(items) | {
            "orders": order_integrity(events, phase) if any(e["action"] == "checkout_intent" for e in items) else None}
    return {
        "events": len(events),
        "start_epoch": events[0]["epoch"] if events else None,
        "end_epoch": events[-1]["epoch"] if events else None,
        "overall": _slice(events),
        "by_phase": phases,
        "by_action": {a: _slice(items) for a, items in sorted(by_action.items())},
        "orders": order_integrity(events),
        "incidents": find_incidents(events, recover_after_ok, min_failures),
        "recovery": _first_failure_recovery(events),
    }

"""Experiment engine: steady state -> approval -> inject -> observe/abort -> rollback -> measure."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

from .planning import commands_for
from .safety import Policy, SafetyViolation, enforce


HEALTHY_STREAK = 3


@dataclass
class Context:
    policy: Policy
    runner: Callable  # runner(cmd) executes one az command
    probe: object  # .check() -> bool
    clock: object  # .now() / .sleep()
    approver: Callable
    subscription: str = ""
    execute: bool = False
    simulate: bool = False
    observe_seconds: float = 120.0
    interval: float = 5.0
    lag_fn: Optional[Callable] = None  # returns replication lag seconds (RPO proxy) or None
    arm: Optional[Callable] = None  # simulation hook: arm(action)


def _steady(ctx: Context, exp: dict) -> bool:
    ss = exp["steadyState"]
    ok = 0
    for _ in range(ss["samples"]):
        ok += bool(ctx.probe.check())
        ctx.clock.sleep(ctx.interval)
    return ok / ss["samples"] >= ss["minSuccessRatio"]


def _result(exp: dict, status: str, **extra) -> dict:
    return {"id": exp["id"], "kind": exp["kind"], "action": exp["action"], "target": exp["target"]["name"],
            "tier": exp["tier"], "hypothesis": exp["hypothesis"], "status": status, **extra}


def run_one(exp: dict, ctx: Context) -> dict:
    # DR-readiness gate: no override. Missing or absent verdicts fail closed, even with --execute.
    ready = exp.get("readiness", {})
    if ready.get("status") != "ready":
        return _result(exp, "blocked", reason=ready.get("reason") or "no DR-readiness verdict (fail closed)",
                       remediation=ready.get("remediation", "run the assessment and readiness checks first"))
    inject, rollback = commands_for(exp, ctx.subscription)
    try:
        enforce(ctx.policy, exp["target"], inject + rollback)
    except SafetyViolation as e:
        return _result(exp, "blocked", reason=str(e))
    if exp["manualSteps"] and not inject:
        return _result(exp, "manual", steps=exp["manualSteps"], note="not executable by the agent")
    plan = {"inject": inject, "rollback": rollback}
    if not (ctx.execute or ctx.simulate):
        return _result(exp, "planned", commands=plan, note="dry run: nothing executed (use --execute to run)")
    if not ctx.approver(exp):
        return _result(exp, "declined", commands=plan)
    if ctx.arm:
        ctx.arm(exp["action"])
    if not _steady(ctx, exp):
        return _result(exp, "precondition-failed", reason="steady state not met before injection; nothing was changed")

    lag = ctx.lag_fn() if ctx.lag_fn else None
    t0 = ctx.clock.now()
    injected, aborted, rolled_back, rollback_error = False, None, False, None
    ok_count = total = consecutive_fail = 0
    first_healthy = None
    streak = 0
    streak_start = 0.0
    try:
        for c in inject:
            ctx.runner(c)
        injected = True
        limit = exp["abortConditions"]["maxSeconds"] if exp["kind"] == "drill" else ctx.observe_seconds
        while ctx.clock.now() - t0 < limit:
            ctx.clock.sleep(ctx.interval)
            ok = bool(ctx.probe.check())
            total += 1
            ok_count += ok
            consecutive_fail = 0 if ok else consecutive_fail + 1
            streak = streak + 1 if ok else 0
            if streak == 1:
                streak_start = ctx.clock.now() - t0
            if exp["kind"] == "chaos" and consecutive_fail >= exp["abortConditions"]["maxConsecutiveProbeFailures"]:
                aborted = f"{consecutive_fail} consecutive probe failures"
                break
            if exp["kind"] == "drill" and streak >= HEALTHY_STREAK:
                first_healthy = streak_start  # recovered: stable healthy probes
                break
    finally:
        if injected and rollback:
            try:
                for c in rollback:
                    ctx.runner(c)
                rolled_back = True
            except Exception as e:  # report it; never swallow silently
                rollback_error = str(e)
    recovery = None
    if rolled_back:
        r0 = ctx.clock.now()
        while ctx.clock.now() - r0 < exp["abortConditions"]["maxSeconds"]:
            if ctx.probe.check():
                recovery = ctx.clock.now() - r0
                break
            ctx.clock.sleep(ctx.interval)

    ratio = ok_count / total if total else 0.0
    out = dict(commands=plan, simulated=ctx.simulate, samples=total, successRatio=round(ratio, 3), aborted=aborted,
               rolledBack=rolled_back, rollbackError=rollback_error, recoverySecondsAfterRollback=recovery,
               replicationLagSecondsBeforeInjection=lag, artifacts=exp["leavesArtifacts"])
    if exp["kind"] == "drill":
        rto = first_healthy if first_healthy is not None else None
        out.update(measuredRtoSeconds=rto, rtoTargetSeconds=exp["rtoTargetMinutes"] * 60, rpoTarget=exp["rpoTarget"],
                   rpoEvidence=("replication lag measured before failover" if lag is not None else "not measured (configure rpoCommand)"))
        verdict = "confirmed" if rto is not None and rto <= exp["rtoTargetMinutes"] * 60 and not aborted else "refuted"
    else:
        verdict = "confirmed" if ratio >= exp["steadyState"]["minSuccessRatio"] and not aborted else "refuted"
    return _result(exp, "executed" if not aborted else "aborted", verdict=verdict, **out)


def run_all(experiments: list, ctx: Context) -> list:
    return [run_one(e, ctx) for e in experiments]

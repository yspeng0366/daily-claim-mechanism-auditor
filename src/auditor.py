"""Auditor core functions for daily claim mechanisms."""

from __future__ import annotations

import datetime
import math
from typing import Any, Callable, Dict, Iterable, List, Tuple

# --------------------------------------------------------------------------- #
# Helper validation utilities
# --------------------------------------------------------------------------- #


def _ensure_type(
    name: str, value: Any, expected: Tuple[type, ...], allow_none: bool = False
) -> None:
    if allow_none and value is None:
        return
    if isinstance(value, bool):
        raise TypeError(f"{name} must be {expected}, not bool")
    if not isinstance(value, expected):
        raise TypeError(f"{name} must be {expected}, got {type(value)}")


def _ensure_non_negative_number(name: str, value: Any) -> None:
    _ensure_type(name, value, (int, float))
    if isinstance(value, bool):
        raise TypeError(f"{name} must be a number, not bool")
    try:
        finite = math.isfinite(value)
    except OverflowError:
        finite = False
    if not finite:
        raise ValueError(f"{name} must be a finite number")
    if value < 0:
        raise ValueError(f"{name} must be non‑negative")


def _ensure_plain_date(name: str, value: Any) -> None:
    if isinstance(value, datetime.datetime):
        raise TypeError(f"{name} must be a datetime.date, not datetime")


def _ensure_future_date(name: str, date_val: datetime.date, today: datetime.date) -> None:
    if date_val > today:
        raise ValueError(f"{name} ({date_val}) cannot be in the future relative to {today}")


# --------------------------------------------------------------------------- #
# Core audit functions
# --------------------------------------------------------------------------- #


_SEVERITY_RANK: Dict[str, int] = {
    "critical": 5,
    "high": 4,
    "medium": 3,
    "low": 2,
    "ok": 1,
}

_VERDICT_TO_SEVERITY: Dict[str, str] = {
    "assigned_no_mechanism": "critical",
    "mechanism_never_ran": "high",
    "stale_success": "high",
    "missed_yesterday": "medium",
    "covered": "ok",
    "expired": "low",
}

_VERDICT_REASONS: Dict[str, str] = {
    "assigned_no_mechanism": "Obligation assigned without any mechanism.",
    "mechanism_never_ran": "Mechanism declared but never succeeded.",
    "stale_success": "Last successful run is stale.",
    "missed_yesterday": "Missed claim(s) in recent days.",
    "covered": "Recent claim covered the obligation.",
    "expired": "Obligation has expired.",
}


def audit_obligation(
    item: dict,
    today: datetime.date,
    stale_after_days: int = 3,
) -> dict:
    """
    Audit a single obligation item.

    Parameters
    ----------
    item : dict
        Must contain the required keys described in the specification.
    today : datetime.date
        The reference date for the audit.
    stale_after_days : int, default 3
        Minimum gap (in days) after which a success is considered stale.
        Must be >= 2 and not a bool.

    Returns
    -------
    dict
        Audit result with fields:
        name, verdict, severity, missed_days, estimated_missed_value,
        mechanism_type, manual_coverage, reason.
    """
    # ------------------------------------------------------------------- #
    # Basic argument validation
    # ------------------------------------------------------------------- #
    if not isinstance(item, dict):
        raise TypeError("item must be a dict")
    if not isinstance(today, datetime.date) or isinstance(today, datetime.datetime):
        raise TypeError("today must be a datetime.date")
    if isinstance(stale_after_days, bool) or not isinstance(stale_after_days, int):
        raise TypeError("stale_after_days must be an int")
    if stale_after_days < 2:
        raise ValueError("stale_after_days must be >= 2")

    # Required fields
    name = item.get("name")
    assigned_date = item.get("assigned_date")
    mechanism_type = item.get("mechanism_type")
    last_success_date = item.get("last_success_date")
    daily_value = item.get("daily_value")

    # Optional fields
    last_attempt_date = item.get("last_attempt_date", None)
    expiry = item.get("expiry", None)

    # ---- name ---------------------------------------------------------- #
    _ensure_type("name", name, (str,))
    if not name.strip():
        raise ValueError("name must be a non-empty string")

    # ---- assigned_date ------------------------------------------------- #
    _ensure_type("assigned_date", assigned_date, (datetime.date,))
    _ensure_plain_date("assigned_date", assigned_date)
    _ensure_future_date("assigned_date", assigned_date, today)

    # ---- mechanism_type ------------------------------------------------ #
    _ensure_type("mechanism_type", mechanism_type, (str,))
    if mechanism_type not in {"cron", "api_trigger", "manual", "none"}:
        raise ValueError(
            "mechanism_type must be one of 'cron', 'api_trigger', 'manual', 'none'"
        )

    # ---- last_success_date -------------------------------------------- #
    if last_success_date is not None:
        _ensure_type("last_success_date", last_success_date, (datetime.date,))
        _ensure_plain_date("last_success_date", last_success_date)
        _ensure_future_date("last_success_date", last_success_date, today)
        if last_success_date < assigned_date:
            raise ValueError("last_success_date cannot be earlier than assigned_date")
    # ---- last_attempt_date -------------------------------------------- #
    if last_attempt_date is not None:
        _ensure_type("last_attempt_date", last_attempt_date, (datetime.date,))
        _ensure_plain_date("last_attempt_date", last_attempt_date)
        _ensure_future_date("last_attempt_date", last_attempt_date, today)
        if last_attempt_date < assigned_date:
            raise ValueError("last_attempt_date cannot be earlier than assigned_date")

    # ---- daily_value --------------------------------------------------- #
    _ensure_non_negative_number("daily_value", daily_value)

    # ---- expiry -------------------------------------------------------- #
    if expiry is not None:
        _ensure_type("expiry", expiry, (datetime.date,))
        _ensure_plain_date("expiry", expiry)
        if expiry < assigned_date:
            raise ValueError("expiry cannot be earlier than assigned_date")
        # expiry in the future is normal: the obligation is still claimable.

    # ------------------------------------------------------------------- #
    # Verdict determination (priority order)
    # ------------------------------------------------------------------- #
    verdict: str
    reason: str

    if expiry is not None and expiry < today:
        verdict = "expired"
        reason = _VERDICT_REASONS[verdict]
    elif mechanism_type == "none":
        verdict = "assigned_no_mechanism"
        reason = _VERDICT_REASONS[verdict]
    elif last_success_date is None:
        verdict = "mechanism_never_ran"
        reason = (
            "Mechanism was attempted but has no recorded success."
            if last_attempt_date is not None
            else _VERDICT_REASONS[verdict]
        )
    else:
        gap = (today - last_success_date).days
        if gap <= 1:
            verdict = "covered"
        elif gap == 2:
            verdict = "missed_yesterday"
        elif gap >= stale_after_days:
            verdict = "stale_success"
        else:  # 2 < gap < stale_after_days
            verdict = "missed_yesterday"
        reason = _VERDICT_REASONS[verdict]

    severity = _VERDICT_TO_SEVERITY[verdict]

    # ------------------------------------------------------------------- #
    # Missed days estimation
    # ------------------------------------------------------------------- #
    missed_days: int
    if last_success_date is not None:
        # Missed window is (last_success, min(yesterday, expiry)]:
        # today is still claimable, days after expiry never were.
        window_end = today - datetime.timedelta(days=1)
        if expiry is not None:
            window_end = min(window_end, expiry)
        missed_days = max(0, (window_end - last_success_date).days)
    else:
        # window end: yesterday or expiry (if earlier)
        window_end = today - datetime.timedelta(days=1)
        if expiry is not None:
            window_end = min(window_end, expiry)
        days = (window_end - assigned_date).days + 1
        missed_days = max(0, days)

    estimated_missed_value = float(missed_days * daily_value)
    if not math.isfinite(estimated_missed_value):
        raise ValueError("estimated_missed_value overflowed; daily_value too large")

    manual_coverage = mechanism_type == "manual"

    return {
        "name": name,
        "verdict": verdict,
        "severity": severity,
        "missed_days": missed_days,
        "estimated_missed_value": estimated_missed_value,
        "mechanism_type": mechanism_type,
        "manual_coverage": manual_coverage,
        "reason": reason,
    }


def audit_obligations(
    items: Iterable[dict],
    today: datetime.date,
    stale_after_days: int = 3,
) -> List[dict]:
    """
    Audit a collection of obligations.

    Returns a list of audit result dicts sorted by severity (descending)
    and then by estimated_missed_value (descending).
    """
    if not isinstance(items, (list, tuple)):
        raise TypeError("items must be a list or tuple")
    # Ensure we have an actual sequence we can iterate multiple times
    items_seq = list(items)

    # Duplicate name detection
    seen = set()
    for it in items_seq:
        if not isinstance(it, dict):
            raise TypeError("each item must be a dict")
        name = it.get("name")
        if not isinstance(name, str):
            raise TypeError("each item name must be a string")
        if name in seen:
            raise ValueError(f"duplicate obligation name detected: {name}")
        seen.add(name)

    results = [
        audit_obligation(it, today, stale_after_days=stale_after_days) for it in items_seq
    ]

    # Sort helpers
    def severity_rank(res: dict) -> int:
        return _SEVERITY_RANK[res["severity"]]

    results.sort(
        key=lambda r: (severity_rank(r), r["estimated_missed_value"]), reverse=True
    )
    return results


def summarize(results: List[dict]) -> dict:
    """
    Produce a summary of audit results.

    Returns a dict with keys:
        counts: dict mapping each possible verdict to its occurrence count,
        total_estimated_missed_value: float,
        worst: list of obligation names with highest severity (empty if none),
        all_covered: bool,
        note: optional explanatory text.
    """
    if not isinstance(results, (list, tuple)):
        raise TypeError("results must be a list or tuple")
    for idx, r in enumerate(results):
        if not isinstance(r, dict):
            raise TypeError(f"result at index {idx} is not a dict")
        required_keys = {
            "name",
            "verdict",
            "severity",
            "missed_days",
            "estimated_missed_value",
            "mechanism_type",
            "manual_coverage",
            "reason",
        }
        if not required_keys.issubset(r.keys()):
            missing = required_keys - r.keys()
            raise ValueError(f"result at index {idx} missing keys: {missing}")
        if r["verdict"] not in _VERDICT_TO_SEVERITY:
            raise ValueError(f"result at index {idx} has unknown verdict: {r['verdict']!r}")
        if r["severity"] != _VERDICT_TO_SEVERITY[r["verdict"]]:
            raise ValueError(f"result at index {idx} severity does not match verdict")
        if not isinstance(r["name"], str) or not r["name"].strip():
            raise ValueError(f"result at index {idx} has invalid name")
        if isinstance(r["missed_days"], bool) or not isinstance(r["missed_days"], int) or r["missed_days"] < 0:
            raise ValueError(f"result at index {idx} has invalid missed_days")
        _ensure_non_negative_number("estimated_missed_value", r["estimated_missed_value"])

    # Initialize counts for all possible verdicts
    all_verdicts = [
        "expired",
        "assigned_no_mechanism",
        "mechanism_never_ran",
        "covered",
        "missed_yesterday",
        "stale_success",
    ]
    counts = {v: 0 for v in all_verdicts}
    total_estimated_missed_value = 0.0
    max_sev_rank = 0
    worst_names: List[str] = []

    for r in results:
        verdict = r["verdict"]
        counts[verdict] += 1
        total_estimated_missed_value += float(r["estimated_missed_value"])

        sev_rank = _SEVERITY_RANK[r["severity"]]
        if sev_rank > max_sev_rank:
            max_sev_rank = sev_rank
            worst_names = [r["name"]]
        elif sev_rank == max_sev_rank:
            worst_names.append(r["name"])

    # If the highest severity is "ok" (rank 1) we consider there is no problem
    if max_sev_rank <= _SEVERITY_RANK["ok"]:
        worst_names = []

    all_covered = bool(results) and all(r["verdict"] == "covered" for r in results)

    summary: dict = {
        "counts": counts,
        "total_estimated_missed_value": total_estimated_missed_value,
        "worst": worst_names,
        "all_covered": all_covered,
    }

    if not results:
        summary["note"] = (
            "Empty result set – not considered a successful audit; no obligations to check."
        )
    return summary

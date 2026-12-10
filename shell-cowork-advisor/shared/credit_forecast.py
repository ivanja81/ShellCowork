"""Offline Cowork credit forecast: predicts credits per run, per month and per year.

Standard library only. Reads one JSON object on standard input, writes JSON (or, with
``--html``, a static credit brief) on standard output. No network, no tenant access, no
task execution. Identical input and calculator version give identical arithmetic.

Prediction basis, in order of preference:

1. A measured or official whole-run basis supplied by the user (pilot ``/cost`` totals).
2. Microsoft's published planning band for the task's complexity tier (light, medium,
   heavy), taken from the Copilot Credits Guide edition named below. The user attests the
   date on which the edition was checked; the band is shown with its source and
   Microsoft's own disclaimer, never as a tariff or guarantee.
"""

import html
import importlib.util
import json
import re
import sys
from datetime import date, timedelta
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal, InvalidOperation, localcontext
from functools import lru_cache
from pathlib import Path

CALCULATOR_VERSION = "2.0.0"

TIERS = ("light", "medium", "heavy")

# Public planning bands for Copilot Cowork tasks. Source: Microsoft Copilot Credits Guide,
# November 2026 edition, section "Copilot Cowork tasks and task types" (document dated
# 2026-10-29, reached through aka.ms/CopilotCredits/LicensingGuide). These are Microsoft's
# rough planning estimates, not prices, entitlements or Shell figures. The input must carry
# the date the edition was checked; an old check is flagged.
PUBLISHED_BANDS = {
    "edition": "Microsoft Copilot Credits Guide, November 2026 edition",
    "section": "Copilot Cowork tasks and task types",
    "locator": "aka.ms/CopilotCredits/LicensingGuide",
    "disclaimer": (
        "These figures are rough planning estimates. Actual credit consumption will vary "
        "based on workflows and usage patterns."
    ),
    "bands": {
        "light": (Decimal(100), Decimal(300)),
        "medium": (Decimal(300), Decimal(700)),
        "heavy": (Decimal(700), None),
    },
    "descriptions": {
        "light": "A handful of knowledge sources, light reasoning, usually one short deliverable.",
        "medium": "Many sources over varying timeframes, structured reasoning, two or more deliverables.",
        "heavy": "Deep analysis and broad source aggregation over long timeframes, many outputs.",
    },
    "examples": {
        "light": "Weekly status update for a team from calendar and priorities.",
        "medium": "Customer-meeting preparation: emails, calendar and files into a briefing, a workbook and a presentation.",
        "heavy": "Six months of exported usage data analysed into a leadership-ready report.",
    },
}

# Public list price of the pay-as-you-go Copilot Credit meter from the same guide edition.
# Used only when the input asks for it, and always labelled as a list price: it is not an
# Shell contract rate and pre-purchase discounts are not applied.
PUBLISHED_LIST_PRICE = {
    "rate": Decimal("0.01"),
    "currency": "USD",
    "label": "Microsoft pay-as-you-go Copilot Credit meter, list price",
    "edition": PUBLISHED_BANDS["edition"],
    "purchase_option": "Pay-as-you-go, billed in arrears",
    "scope": (
        "Copilot Credits only, at list price. Not a Shell contract rate; pre-purchase plan "
        "discounts of 5 to 20 percent are not applied. Excludes Microsoft Copilot licences, "
        "connectors and third-party services."
    ),
}
P3_FIRST_TIER_CREDITS = Decimal(300000)  # Pre-purchase plan tier 1 (5 percent) in the same edition.
CHECK_MAX_AGE_DAYS = 90

# Complexity signals from the sizing reference: the highest tier triggered wins.
HISTORY_TIERS = {"thread_day": "light", "week_project": "medium", "quarter_broad": "heavy"}
SIGNAL_LABELS = {
    "deliverables": "Deliverables",
    "consequential_actions": "Consequential actions",
    "systems": "Distinct systems (mail, calendar, Teams, SharePoint or OneDrive, external)",
    "history": "History covered",
}
SIGNAL_RULES = {
    "deliverables": "0-1 light, 2-3 medium, 4+ heavy",
    "consequential_actions": "0-1 light, 2-5 medium, 6+ heavy",
    "systems": "1 light, 2-3 medium, 4+ heavy",
    "history": "thread or day light, week or project medium, quarter or broad heavy",
}

_CONTROL_CHARACTERS = re.compile(
    "[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2066-\u2069\ufeff]"
)


# --- Input validation ----------------------------------------------------------------


def _object(value, path):
    if not isinstance(value, dict):
        raise TypeError(f"{path} must be an object")
    return value


def _list(value, path):
    if not isinstance(value, list):
        raise TypeError(f"{path} must be a list")
    return value


def _text(value, path):
    if not isinstance(value, str) or not value.strip() or len(value) > 4000:
        raise ValueError(f"{path} must be non-empty text of at most 4000 characters")
    if _CONTROL_CHARACTERS.search(value):
        raise ValueError(f"{path} must not contain control or bidirectional formatting characters")
    return value.strip()


def _optional_text(obj, key, path, gaps, gap_text=None):
    value = obj.get(key)
    if value is None:
        gaps.append(gap_text or f"{path}.{key} is missing")
        return None
    return _text(value, f"{path}.{key}")


def _flag(value, path):
    if value is not None and not isinstance(value, bool):
        raise TypeError(f"{path} must be true, false or null")
    return value


def _date(value, path):
    if not isinstance(value, str):
        raise TypeError(f"{path} must be an ISO date (YYYY-MM-DD)")
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise ValueError(f"{path} must be an ISO date (YYYY-MM-DD)") from error


def _dated(obj, key, path, as_of, gaps):
    value = obj.get(key)
    if value is None:
        gaps.append(f"{path}.{key} is missing")
        return None
    parsed = _date(value, f"{path}.{key}")
    if parsed > as_of:
        raise ValueError(f"{path}.{key} is later than as_of")
    return value


def _number(value, path):
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        raise TypeError(f"{path} must be a number")
    try:
        number = Decimal(str(value))
    except InvalidOperation as error:
        raise ValueError(f"{path} must be a number") from error
    if not number.is_finite():
        raise ValueError(f"{path} must be finite")
    if number < 0:
        raise ValueError(f"{path} must not be negative")
    if number > Decimal("1e12"):
        raise ValueError(f"{path} is implausibly large")
    return number


def _integer(value, path, minimum=0):
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{path} must be a whole number")
    if value < minimum:
        raise ValueError(f"{path} must be at least {minimum}")
    if value > 1_000_000:
        raise ValueError(f"{path} is implausibly large")
    return value


def _interval(value, path):
    pair = _list(value, path)
    if len(pair) != 2:
        raise ValueError(f"{path} must be [low, high]")
    low = _number(pair[0], f"{path}[0]")
    high = None if pair[1] is None else _number(pair[1], f"{path}[1]")
    if high is not None and high < low:
        raise ValueError(f"{path} high must not be below low")
    return (low, high)


def _samples(value, path):
    values = _list(value, path)
    if not values:
        raise ValueError(f"{path} must contain at least one observation")
    if len(values) > 1000:
        raise ValueError(f"{path} contains too many observations")
    return [_number(item, f"{path}[{index}]") for index, item in enumerate(values)]


def _evidence_range(obj, path):
    """A measured basis supplies samples (min to max); an official one supplies a range."""
    kind = obj.get("type")
    if kind == "measured":
        if "range" in obj:
            raise ValueError(f"{path}: a measured basis uses samples, not range")
        samples = _samples(obj.get("samples"), f"{path}.samples")
        return (min(samples), max(samples)), len(samples)
    if kind == "official":
        if "samples" in obj:
            raise ValueError(f"{path}: an official basis uses range, not samples")
        return _interval(obj.get("range"), f"{path}.range"), None
    raise ValueError(f"{path}.type must be measured or official")


# --- Arithmetic ----------------------------------------------------------------------


def _render_number(value):
    if value is None:
        return None
    text = format(value.normalize(), "f")
    return text if text != "-0" else "0"


def _render_interval(value):
    return None if value is None else [_render_number(value[0]), _render_number(value[1])]


def _span_text(rendered):
    """Plain-text range from a rendered interval: ['300', '700'] -> '300 to 700 credits'."""
    low, high = rendered
    if high is None:
        return f"{low}+ credits"
    return f"{low} credits" if low == high else f"{low} to {high} credits"


def _add(left, right):
    high = None if left[1] is None or right[1] is None else left[1] + right[1]
    return (left[0] + right[0], high)


def _multiply(interval, factor):
    high = None if interval[1] is None else interval[1] * factor
    return (interval[0] * factor, high)


def _tier_of(signal, value):
    if signal == "history":
        return HISTORY_TIERS[value]
    if signal == "deliverables":
        return "light" if value <= 1 else "medium" if value <= 3 else "heavy"
    if signal == "consequential_actions":
        return "light" if value <= 1 else "medium" if value <= 5 else "heavy"
    return "light" if value <= 1 else "medium" if value <= 3 else "heavy"  # systems


def _band_position(interval, band):
    """Where a measured min-max sits against a published band, as plain words."""
    low, high = interval
    band_low, band_high = band
    if high is not None and high < band_low:
        return "below the published band"
    if band_high is not None and low > band_high:
        return "above the published band"
    if low >= band_low and (band_high is None or (high is not None and high <= band_high)):
        return "inside the published band"
    return "overlapping the published band"


# --- Sections ------------------------------------------------------------------------


def _task(data, gaps, detail_gaps, assumptions):
    task = _object(data.get("task"), "task")
    details = {}
    for key in ("summary", "model", "sources", "outputs"):
        details[key] = _optional_text(task, key, "task", detail_gaps)
    tools = task.get("tools")
    if tools is None:
        detail_gaps.append("task.tools is missing: list the tools or actions the run will use")
        tools = []
    else:
        tools = [_text(item, "task.tools item") for item in _list(tools, "task.tools")]
        if len(tools) != len(set(tools)):
            raise ValueError("task.tools contains duplicates")
        if len(tools) > 50:
            raise ValueError("task.tools lists too many tools")
    details["tools"] = tools
    for key in ("max_retries", "max_revisions"):
        value = task.get(key)
        if value is None:
            details[key] = None
            if key == "max_retries":
                assumptions.append("task.max_retries not stated; sensitivity assumes one retry per run")
            else:
                assumptions.append("task.max_revisions not stated; shown as not stated, not modelled")
        else:
            details[key] = _integer(value, f"task.{key}")

    signals, reasons = {}, []
    for key in ("deliverables", "consequential_actions", "systems"):
        value = task.get(key)
        if value is None:
            gaps.append(f"Complexity signal task.{key} is missing")
            signals[key] = None
        else:
            signals[key] = _integer(value, f"task.{key}", 1 if key == "systems" else 0)
    history = task.get("history")
    if history is None:
        gaps.append("Complexity signal task.history is missing")
    elif history not in HISTORY_TIERS:
        raise ValueError("task.history must be thread_day, week_project or quarter_broad")
    signals["history"] = history
    tier = None
    if all(value is not None for value in signals.values()):
        tiers = {key: _tier_of(key, value) for key, value in signals.items()}
        tier = max(tiers.values(), key=TIERS.index)
        reasons = [
            {"signal": key, "value": value, "tier": tiers[key]}
            for key, value in signals.items()
        ]
    details.update({"signals": signals, "tier": tier, "tier_reasons": reasons})
    return details


def _bands(data, as_of, assumptions):
    bands = data.get("bands")
    if bands is None:
        return None
    bands = _object(bands, "bands")
    if bands.get("source") != "published":
        raise ValueError("bands.source must be published; supply a measured basis for anything else")
    checked = _date(bands.get("checked_on"), "bands.checked_on")
    if checked > as_of:
        raise ValueError("bands.checked_on is later than as_of")
    stale = (as_of - checked) > timedelta(days=CHECK_MAX_AGE_DAYS)
    if stale:
        assumptions.append(
            f"The published band was last checked on {checked.isoformat()}, more than "
            f"{CHECK_MAX_AGE_DAYS} days before this forecast; re-check the current guide edition"
        )
    return {"checked_on": checked.isoformat(), "stale": stale}


MINIMUM_SAMPLES = 3  # Fewer comparable observations are shown as reference, not as the headline.


def _basis(data, as_of):
    """Return (interval, summary, reasons); non-empty reasons mean the basis is reference only."""
    basis = data.get("basis")
    if basis is None:
        return None, None, []
    basis = _object(basis, "basis")
    if basis.get("unit") != "credits_per_run":
        raise ValueError("basis.unit must be credits_per_run; persona day rates are separate")
    interval, sample_size = _evidence_range(basis, "basis")
    reasons = []
    source = _optional_text(basis, "source", "basis", reasons)
    as_of_text = _dated(basis, "as_of", "basis", as_of, reasons)
    if basis.get("scope") not in ("whole_run", "partial"):
        raise ValueError("basis.scope must be whole_run or partial")
    if basis["scope"] != "whole_run":
        reasons.append("the observations do not cover the whole run")
    for key in ("comparable", "covers_all_credits"):
        if _flag(basis.get(key), f"basis.{key}") is not True:
            reasons.append(f"basis.{key} is not confirmed as true")
    if sample_size is not None and sample_size < MINIMUM_SAMPLES:
        reasons.append(
            f"only {sample_size} observation(s) were supplied; at least {MINIMUM_SAMPLES} comparable "
            "whole-run totals are needed"
        )
    includes_planning = _flag(basis.get("includes_planning"), "basis.includes_planning")
    summary = {
        "kind": basis["type"],
        "source": source,
        "as_of": as_of_text,
        "sample_size": sample_size,
        "scope": basis["scope"],
        "includes_planning": includes_planning,
    }
    return interval, summary, reasons


def _planning(data, as_of, basis_summary, gaps):
    planning = data.get("planning")
    if basis_summary and basis_summary["includes_planning"] is True:
        if planning is not None:
            raise ValueError("planning cannot be added when basis already includes planning")
        return {"treatment": "included_in_basis", "credits": None, "count": None}, None, None
    if planning is None:
        return {"treatment": "none", "credits": None, "count": None}, None, None
    planning = _object(planning, "planning")
    interval, sample_size = _evidence_range(planning, "planning")
    frequency = planning.get("frequency")
    if frequency not in ("once", "per_run"):
        raise ValueError("planning.frequency must be once or per_run")
    count = None
    if frequency == "once":
        count = _integer(planning.get("count"), "planning.count", 1)
    elif "count" in planning:
        raise ValueError("planning.count is only valid for one-time planning")
    summary = {
        "treatment": f"separate_{frequency}",
        "credits": _render_interval(interval),
        "count": count,
        "source": _optional_text(planning, "source", "planning", gaps),
        "as_of": _dated(planning, "as_of", "planning", as_of, gaps),
        "sample_size": sample_size,
    }
    return summary, interval, frequency


def _usage(data, gaps, assumptions):
    usage = data.get("usage")
    if usage is None:
        gaps.append("usage.users and usage.runs_per_user_per_month are missing")
        return None, None, None, None
    usage = _object(usage, "usage")
    users, runs = usage.get("users"), usage.get("runs_per_user_per_month")
    if users is None or runs is None:
        gaps.append("usage.users and usage.runs_per_user_per_month are missing")
        return None, None, None, None
    users = _integer(users, "usage.users", 1)
    runs = _number(runs, "usage.runs_per_user_per_month")
    if runs == 0:
        raise ValueError("usage.runs_per_user_per_month must be greater than zero")
    confirmed = _flag(usage.get("confirmed"), "usage.confirmed")
    if confirmed is not True:
        assumptions.append(
            f"Usage of {users} {'user' if users == 1 else 'users'} x {_plural(_render_number(runs), 'run')} per month is a planning "
            "assumption, not a confirmed volume"
        )
    return users, runs, Decimal(users) * runs, confirmed


def _price(data, as_of, gaps, assumptions):
    price = data.get("price")
    if price is None:
        gaps.append("No credit price supplied: add price.use published_list or a confirmed rate")
        return None
    price = _object(price, "price")
    if price.get("use") == "published_list":
        checked = _date(price.get("checked_on"), "price.checked_on")
        if checked > as_of:
            raise ValueError("price.checked_on is later than as_of")
        if (as_of - checked) > timedelta(days=CHECK_MAX_AGE_DAYS):
            assumptions.append(
                f"The published list price was last checked on {checked.isoformat()}; re-check "
                "the current guide edition"
            )
        assumptions.append("Money is at Microsoft's list price, not a Shell contract rate")
        return {
            "kind": "published_list",
            "rate": PUBLISHED_LIST_PRICE["rate"],
            "currency": PUBLISHED_LIST_PRICE["currency"],
            "source": f"{PUBLISHED_LIST_PRICE['label']}; {PUBLISHED_LIST_PRICE['edition']}",
            "as_of": checked.isoformat(),
            "purchase_option": PUBLISHED_LIST_PRICE["purchase_option"],
            "scope": PUBLISHED_LIST_PRICE["scope"],
        }
    if "use" in price:
        raise ValueError("price.use must be published_list, or omit it and supply a confirmed rate")
    rate = price.get("rate")
    if rate is None:
        gaps.append("price.rate is missing")
    else:
        rate = _number(rate, "price.rate")
        if rate == 0:
            raise ValueError(
                "price.rate must be greater than zero; record a licence-covered or free "
                "stream as an exclusion, not a zero tariff"
            )
    currency = price.get("currency")
    if currency is None:
        gaps.append("price.currency is missing")
    elif not isinstance(currency, str) or not re.fullmatch(r"[A-Z]{3}", currency):
        raise ValueError("price.currency must be a three-letter uppercase code")
    summary = {
        "kind": "confirmed",
        "rate": rate,
        "currency": currency,
        "source": _optional_text(price, "source", "price", gaps),
        "as_of": _dated(price, "as_of", "price", as_of, gaps),
        "purchase_option": _optional_text(price, "purchase_option", "price", gaps),
        "scope": _optional_text(price, "scope", "price", gaps),
    }
    return None if gaps else summary


def _benchmark(value, as_of):
    if value is None:
        return None
    benchmark = _object(value, "benchmark")
    if benchmark.get("unit") != "credits_per_user_day":
        raise ValueError("benchmark.unit must be credits_per_user_day")
    gaps = []
    source = _optional_text(benchmark, "source", "benchmark", gaps)
    as_of_text = _dated(benchmark, "as_of", "benchmark", as_of, gaps)
    assumptions = _optional_text(benchmark, "assumptions", "benchmark", gaps)
    if gaps:
        raise ValueError("; ".join(gaps))
    daily = _interval(benchmark.get("range"), "benchmark.range")
    if daily[1] is None:
        raise ValueError("benchmark.range needs both bounds")
    users = _integer(benchmark.get("users"), "benchmark.users", 1)
    days = _integer(benchmark.get("days_per_month"), "benchmark.days_per_month", 1)
    if days > 31:
        raise ValueError("benchmark.days_per_month must be at most 31")
    return {
        "source": source,
        "as_of": as_of_text,
        "assumptions": assumptions,
        "credits_per_user_day": _render_interval(daily),
        "users": users,
        "days_per_month": days,
        "monthly_credits": _render_interval(_multiply(daily, Decimal(users) * Decimal(days))),
        "disclaimer": (
            "Persona reference only: a per-user daily planning band for a whole team, not "
            "this task's per-run forecast. Do not divide it into a per-run rate."
        ),
    }


def _calibration(value, as_of, gaps):
    if value is None:
        gaps.append("No independent completed-run comparison supplied")
        return None
    calibration = _object(value, "calibration")
    local = []
    source = _optional_text(calibration, "source", "calibration", local)
    issued = calibration.get("forecast_issued_on")
    observed_on = calibration.get("observed_as_of")
    if issued is None or observed_on is None:
        local.append("calibration dates are missing")
    else:
        issued_date = _date(issued, "calibration.forecast_issued_on")
        observed_date = _date(observed_on, "calibration.observed_as_of")
        if observed_date > as_of:
            raise ValueError("calibration.observed_as_of is later than as_of")
        if issued_date >= observed_date:
            local.append("The forecast must be issued before the observations")
    for key in ("independent", "comparable"):
        if _flag(calibration.get(key), f"calibration.{key}") is not True:
            local.append(f"calibration.{key} is not confirmed")
    forecast = _interval(calibration.get("forecast"), "calibration.forecast")
    observed = _samples(calibration.get("observed"), "calibration.observed")
    if local:
        gaps.extend(local)
        return None
    within = sum(1 for item in observed if forecast[0] <= item and (forecast[1] is None or item <= forecast[1]))
    below = sum(1 for item in observed if item < forecast[0])
    above = sum(1 for item in observed if forecast[1] is not None and item > forecast[1])
    overestimate = max((forecast[0] - item for item in observed), default=Decimal(0))
    underestimate = (
        max((item - forecast[1] for item in observed), default=Decimal(0)) if forecast[1] is not None else Decimal(0)
    )
    return {
        "source": source,
        "forecast_issued_on": issued,
        "observed_as_of": observed_on,
        "forecast": _render_interval(forecast),
        "sample_size": len(observed),
        "within_range": within,
        "below_range": below,
        "above_range": above,
        "max_overestimate": _render_number(max(overestimate, Decimal(0))),
        "max_underestimate": _render_number(max(underestimate, Decimal(0))),
        "disclaimer": "A count of hits and misses on a small sample, not validated accuracy.",
    }


# --- Estimate ------------------------------------------------------------------------


def _estimate(data):
    data = _object(data, "input")
    if data.get("version") != "2":
        raise ValueError("version must be 2")
    as_of_text = data.get("as_of")
    as_of = _date(as_of_text, "as_of")
    scenario = _text(data.get("scenario"), "scenario")
    task_gaps, detail_gaps, monthly_gaps, cost_gaps, calibration_gaps = [], [], [], [], []
    assumptions = []

    task = _task(data, task_gaps, detail_gaps, assumptions)
    bands = _bands(data, as_of, assumptions)
    basis_range, basis_summary, basis_reasons = _basis(data, as_of)

    # Published band for the tier, always shown when a tier is known.
    published = None
    if task["tier"] is not None:
        band = PUBLISHED_BANDS["bands"][task["tier"]]
        published = {
            "tier": task["tier"],
            "range": _render_interval(band),
            "edition": PUBLISHED_BANDS["edition"],
            "section": PUBLISHED_BANDS["section"],
            "locator": PUBLISHED_BANDS["locator"],
            "disclaimer": PUBLISHED_BANDS["disclaimer"],
            "checked_on": bands["checked_on"] if bands else None,
            "stale": bands["stale"] if bands else None,
        }

    # Choose the per-run basis. Supplied observations that do not qualify stay visible as reference.
    execution, basis, reference = None, None, None
    if basis_range is not None and not basis_reasons:
        execution = basis_range
        basis = dict(basis_summary)
        basis["label"] = (
            f"{basis_summary['sample_size']} observed whole-run total(s), minimum to maximum"
            if basis_summary["sample_size"] else "Official per-run range"
        )
        if published:
            basis["against_published_band"] = _band_position(execution, PUBLISHED_BANDS["bands"][task["tier"]])
    elif basis_range is not None:
        reference = dict(basis_summary)
        reference["range"] = _render_interval(basis_range)
        reference["not_used_because"] = basis_reasons
        if published:
            reference["against_published_band"] = _band_position(basis_range, PUBLISHED_BANDS["bands"][task["tier"]])
    if execution is None and published is not None and bands is not None:
        execution = PUBLISHED_BANDS["bands"][task["tier"]]
        basis = {
            "kind": "published_band",
            "label": f"Microsoft published planning band for a {task['tier']} task",
            "source": f"{PUBLISHED_BANDS['edition']}, {PUBLISHED_BANDS['section']}",
            "as_of": bands["checked_on"],
            "sample_size": None,
            "scope": "whole_run",
            "includes_planning": None,
        }
    elif execution is None and published is not None:
        task_gaps.append(
            "bands.source published with bands.checked_on is missing: attest the guide check, "
            "or supply a qualifying measured basis"
        )
    if reference is not None:
        shown = f"{reference['sample_size']} supplied observation(s)" if reference["sample_size"] else "the supplied per-run range"
        if execution is None:
            task_gaps.append(f"The supplied basis cannot drive the forecast: {'; '.join(basis_reasons)}")
        else:
            assumptions.append(
                f"The forecast uses the published band, not {shown} ({_span_text(reference['range'])}): "
                + "; ".join(basis_reasons)
            )

    planning, planning_range, frequency = _planning(data, as_of, basis if basis else None, detail_gaps)
    inclusive, once_range = execution, None
    if execution is not None and planning_range is not None:
        if frequency == "per_run":
            inclusive = _add(execution, planning_range)
            if basis["kind"] == "published_band":
                assumptions.append(
                    "Planning per run is added on top of Microsoft's per-task band, which may already "
                    "include some planning; check for double counting"
                )
        else:
            once_range = planning_range

    lower_bound_reason = None
    if execution is None:
        status = "not_estimated"
    elif inclusive[1] is None:
        status = "predicted_lower_bound"
        if execution[1] is None and basis["kind"] == "published_band":
            lower_bound_reason = "The heavy band has no published upper limit"
        elif execution[1] is None:
            lower_bound_reason = "The supplied per-run range has no upper limit"
        else:
            lower_bound_reason = "The planning allowance per run has no upper limit"
        assumptions.append(
            f"{lower_bound_reason}; per-run, monthly and yearly figures are lower bounds until a "
            "pilot bounds the task"
        )
    else:
        status = "predicted"

    # Sensitivity: one tier heavier, and every run hitting its retry limit.
    sensitivity = {"heavier_tier": None, "retries_exhausted": None}
    if execution is not None and task["tier"] is not None:
        index = TIERS.index(task["tier"])
        if index + 1 < len(TIERS):
            heavier = TIERS[index + 1]
            heavier_run = PUBLISHED_BANDS["bands"][heavier]
            if frequency == "per_run" and planning_range is not None:
                heavier_run = _add(heavier_run, planning_range)
            if heavier_run[0] > inclusive[0]:
                sensitivity["heavier_tier"] = {
                    "tier": heavier,
                    "basis": "published band" if basis["kind"] == "published_band" else "published band instead of your measured runs",
                    "credits_per_run": _render_interval(heavier_run),
                    "_run": heavier_run,
                }
        retries = task["max_retries"] if task["max_retries"] is not None else 1
        factor = Decimal(1 + retries)
        sensitivity["retries_exhausted"] = {
            "retries": retries,
            "credits_per_run": _render_interval(_multiply(inclusive, factor)),
        }

    users, runs, total_runs, confirmed = _usage(data, monthly_gaps, assumptions)
    first_month = following = first_year = None
    if execution is None:
        monthly_gaps.append("No per-run forecast, so no monthly or yearly total")
    if execution is not None and total_runs is not None:
        following = _multiply(inclusive, total_runs)
        once_total = _multiply(once_range, Decimal(planning["count"])) if once_range else (Decimal(0), Decimal(0))
        first_month = _add(following, once_total)
        first_year = _add(_multiply(following, Decimal(12)), once_total)
        if sensitivity["heavier_tier"]:
            sensitivity["heavier_tier"]["credits_per_month"] = _render_interval(
                _multiply(sensitivity["heavier_tier"]["_run"], total_runs)
            )
        if sensitivity["retries_exhausted"]:
            factor = Decimal(1 + sensitivity["retries_exhausted"]["retries"])
            sensitivity["retries_exhausted"]["credits_per_month"] = _render_interval(
                _multiply(_multiply(inclusive, factor), total_runs)
            )

    price_assumptions = []
    price = _price(data, as_of, cost_gaps, price_assumptions)
    cost = None
    if price is not None and first_month is None:
        cost_gaps.append("Monthly credits are unavailable, so no money figure")
    if price is not None and first_month is not None:
        assumptions.extend(price_assumptions)
        rate = price["rate"]
        if first_year[0] >= P3_FIRST_TIER_CREDITS:
            p3_position = "reaches"
        elif first_year[1] is None or first_year[1] >= P3_FIRST_TIER_CREDITS:
            p3_position = "crosses"
        else:
            p3_position = "below"
        share = _multiply(first_year, Decimal(100) / P3_FIRST_TIER_CREDITS)
        cost = {
            "kind": price["kind"],
            "currency": price["currency"],
            "rate_per_credit": _render_number(rate),
            "source": price["source"],
            "as_of": price["as_of"],
            "purchase_option": price["purchase_option"],
            "scope": price["scope"],
            "first_month": _render_interval(_multiply(first_month, rate)),
            "following_month": _render_interval(_multiply(following, rate)),
            "first_year": _render_interval(_multiply(first_year, rate)),
            "first_year_against_prepurchase_tier_1": p3_position,
            "first_year_share_of_prepurchase_tier_1_percent": _render_interval(share),
            "prepurchase_tier_1_credits": _render_number(P3_FIRST_TIER_CREDITS),
        }
        if sensitivity["heavier_tier"]:
            del sensitivity["heavier_tier"]["_run"]
    elif sensitivity["heavier_tier"]:
        del sensitivity["heavier_tier"]["_run"]

    benchmark = _benchmark(data.get("benchmark"), as_of)
    calibration = _calibration(data.get("calibration"), as_of, calibration_gaps)

    return {
        "version": "2",
        "calculator_version": CALCULATOR_VERSION,
        "scenario": scenario,
        "as_of": as_of_text,
        "task": task,
        "per_run": {
            "status": status,
            "lower_bound_reason": lower_bound_reason,
            "credits": _render_interval(execution),
            "inclusive_credits": _render_interval(inclusive),
            "basis": basis,
            "reference_basis": reference,
            "published_band": published,
            "planning": planning,
            "sensitivity": sensitivity,
        },
        "monthly": {
            "users": users,
            "runs_per_user_per_month": _render_number(runs) if runs is not None else None,
            "runs": _render_number(total_runs) if total_runs is not None else None,
            "confirmed": confirmed,
            "first_month_credits": _render_interval(first_month),
            "following_month_credits": _render_interval(following),
            "first_year_credits": _render_interval(first_year),
            "cost": cost,
        },
        "benchmark": benchmark,
        "calibration": calibration,
        "assumptions": assumptions,
        "gaps": {
            "task": task_gaps,
            "details": detail_gaps,
            "monthly": monthly_gaps,
            "cost": cost_gaps,
            "calibration": calibration_gaps,
        },
        "warnings": [
            (
                "Published bands are Microsoft's rough planning estimates; measured runs are a "
                "minimum-to-maximum of a few observations. Neither is a guaranteed limit."
            ),
            "Task signals, usage and evidence are user-supplied; the calculator cannot verify or enforce them.",
            "Licences, connectors and third-party services are billed separately and are not included.",
        ],
    }


def estimate(data):
    with localcontext() as context:
        context.prec = 80
        return _estimate(data)


# --- HTML credit brief ---------------------------------------------------------------

STATUS = {
    "predicted": ("Predicted", "predicted"),
    "predicted_lower_bound": ("Predicted - lower bound only", "partial"),
    "not_estimated": ("Not predicted yet", "blocked"),
}

PLANNING_TEXT = {
    "none": "No separate planning or set-up effort was supplied, so none is added.",
    "included_in_basis": "Planning is included in the measured runs and is not added again.",
    "separate_once": "One-time set-up, counted in the first month and the first year only.",
    "separate_per_run": "Separate planning added to every run.",
}

# How firm a per-run figure is, by the kind of basis behind it: (tag class, words).
FIRMNESS = {
    "published_band": ("partial", "Planning estimate"),
    "measured": ("", "Measured"),
    "official": ("info", "Official range"),
}
BAR_SCALE = Decimal(1000)  # Credits per run shown at full width of the ladder.

def _h(value):
    """Render any value as escaped plain text; absent values are said, not hidden."""
    if value is None:
        return "not supplied"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return html.escape(str(value), quote=True)


def _fmt(text):
    """Group thousands in a rendered decimal string: 8400 -> 8,400; 60.5 stays 60.5."""
    if text is None:
        return "?"
    number = Decimal(text)
    grouped = f"{number:,f}"
    return grouped.rstrip("0").rstrip(".") if "." in grouped else grouped


def _span(interval, unit="credits"):
    if interval is None:
        return "Not predicted"
    low, high = interval
    if high is None:
        text = f"{_fmt(low)}+"
    elif low == high:
        text = _fmt(low)
    else:
        text = f"{_fmt(low)} to {_fmt(high)}"
    return f"{text} {unit}" if unit else text


def _money(interval, currency):
    """Money to two decimals: the low end rounds down and the high end rounds up."""
    low = Decimal(interval[0]).quantize(Decimal("0.01"), rounding=ROUND_FLOOR)
    if interval[1] is None:
        return f"{_h(currency)} {low:,.2f}+"
    high = Decimal(interval[1]).quantize(Decimal("0.01"), rounding=ROUND_CEILING)
    text = f"{low:,.2f}" if low == high else f"{low:,.2f} to {high:,.2f}"
    return f"{_h(currency)} {text}"


def _percent(rendered):
    """Shares to one decimal: low rounds down, high rounds up; ['14.4', '33.6'] stays a rendered pair."""
    low = Decimal(rendered[0]).quantize(Decimal("0.1"), rounding=ROUND_FLOOR)
    high = None if rendered[1] is None else Decimal(rendered[1]).quantize(Decimal("0.1"), rounding=ROUND_CEILING)
    return [_render_number(low), None if high is None else _render_number(high)]


def _items(values, escape=True):
    if not values:
        return ""
    return "<ul>" + "".join(f"<li>{_h(value) if escape else value}</li>" for value in values) + "</ul>"


def _rows(pairs):
    return "<dl>" + "".join(f"<dt>{_h(key)}</dt><dd>{value}</dd>" for key, value in pairs) + "</dl>"


def _step(value):
    """Nearest 5 percent step of the ladder scale, as a class suffix."""
    pct = (Decimal(value) / BAR_SCALE * 100).quantize(Decimal(1))
    return str(int(min(Decimal(100), max(Decimal(0), (pct / 5).quantize(Decimal(1)) * 5))))


def _ladder(chosen):
    items = []
    for tier in TIERS:
        low, high = PUBLISHED_BANDS["bands"][tier]
        left = _step(low)
        if high is None:
            width = str(100 - int(left))
            fill = f'<span class="fill open l{left} w{width}"></span>'
        else:
            width = str(max(5, int(_step(high)) - int(left)))
            fill = f'<span class="fill l{left} w{width}"></span>'
        items.append(
            f'<li class="{"chosen" if tier == chosen else ""}">'
            f'<span class="name">{_h(tier.capitalize())} task<br><span class="small">'
            f"{_span(PUBLISHED_BANDS['bands'][tier])}</span></span>"
            f'<span class="track">{fill}</span>'
            f'<span class="desc">{_h(PUBLISHED_BANDS["descriptions"][tier])} '
            f'<span class="small">Example: {_h(PUBLISHED_BANDS["examples"][tier])}</span></span></li>'
        )
    return '<ol class="ladder">' + "".join(items) + "</ol>"


def _signal_table(task):
    rows = []
    for reason in task["tier_reasons"]:
        key = reason["signal"]
        value = reason["value"]
        shown = value.replace("_", " or ") if key == "history" else value
        hit = reason["tier"] == task["tier"]
        rows.append(
            f'<tr class="{"hit" if hit else ""}"><td>{_h(SIGNAL_LABELS[key])}</td>'
            f"<td>{_h(shown)}</td><td>{_h(reason['tier'])}</td><td>{_h(SIGNAL_RULES[key])}</td></tr>"
        )
    return (
        '<div class="table-wrap"><table><thead><tr><th>Signal</th><th>This task</th>'
        "<th>Tier triggered</th><th>Rule</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table></div>"
    )


def _plural(count, word):
    """'1 run', '12 runs': count is a rendered number or an int."""
    return f"{_fmt(str(count))} {word}" + ("" if str(count) == "1" else "s")


def _upfront(result):
    """Why this is a forecast and not cost management, plus the two words a reader must know."""
    if result["per_run"]["status"] == "not_estimated":
        return (
            '<p class="upfront-line"><strong>Upfront, not afterwards:</strong> '
            "Not predicted yet: inputs are missing, see risks and blockers. Nothing has run.</p>"
        )
    return (
        '<p class="upfront-line"><strong>Upfront, not afterwards:</strong> this forecast is made before the task '
        "runs; /cost and the bill show credits only once spent. Credits are the unit Microsoft bills Cowork in; "
        "a run is one complete execution of the task.</p>"
    )


def _cost_of(credits, cost):
    """Money for a rendered credit interval at the forecast's own rate; None without a price."""
    if not cost or credits is None:
        return None
    rate = Decimal(cost["rate_per_credit"])
    low, high = credits
    return [str(Decimal(low) * rate), None if high is None else str(Decimal(high) * rate)]


def _what_if(result):
    """The expected month and what could push it up: (key, label, credits a month, credits per run)."""
    monthly, per_run = result["monthly"], result["per_run"]
    if monthly["following_month_credits"] is None:
        return []
    rows = [("expected", "Expected", monthly["following_month_credits"], per_run["inclusive_credits"])]
    retries = per_run["sensitivity"]["retries_exhausted"]
    if retries and retries.get("credits_per_month"):
        count = retries["retries"]
        label = "If every run uses its retry" if count == 1 else f"If every run uses its {count} retries"
        rows.append(("retries", label, retries["credits_per_month"], retries["credits_per_run"]))
    heavier = per_run["sensitivity"]["heavier_tier"]
    if heavier and heavier.get("credits_per_month"):
        rows.append((
            "heavier", f"If the task turns out {heavier['tier']}", heavier["credits_per_month"],
            heavier["credits_per_run"],
        ))
    return rows


def _range_chart(result):
    """One bar per case on a shared scale: what a month is expected to cost and what it could reach."""
    rows = _what_if(result)
    if not rows:
        return ""
    cost = result["monthly"]["cost"]
    top = max(Decimal(value) for _, _, interval, _ in rows for value in interval if value is not None)
    if top <= 0:
        return ""

    def step(value):
        pct = Decimal(value) / top * 100
        return int(min(Decimal(100), max(Decimal(0), (pct / 5).quantize(Decimal(1)) * 5)))

    items = []
    for key, label, interval, _run in rows:
        low, high = interval
        left = min(step(low), 95)
        if high is None:
            fill = f'<span class="fill open l{left} w{100 - left}"></span>'
        else:
            fill = f'<span class="fill l{left} w{min(max(5, step(high) - left), 100 - left)}"></span>'
        money = _cost_of(interval, cost)
        value = (
            f"<strong>{_money(money, cost['currency'])}</strong> <span class=\"small\">{_span(interval)}</span>"
            if money else f"<strong>{_span(interval)}</strong>"
        )
        items.append(
            f'<li class="{key}"><span class="name">{_h(label)}</span>'
            f'<span class="track">{fill}</span><span class="val">{value}</span></li>'
        )
    return '<ol class="bars" aria-label="What a month could cost">' + "".join(items) + "</ol>"


def _more(summary, body):
    """Detail a reader may open; closed by default so the page shows only the answer."""
    return f'<details class="more"><summary>{_h(summary)}</summary><div class="more-body">{body}</div></details>'


def _flow(result):
    """How the headline number is built, left to right: tier, per run, runs, per month, money."""
    task, per_run, monthly = result["task"], result["per_run"], result["monthly"]
    cost = monthly["cost"]
    steps = []
    if task["tier"]:
        steps.append(("Task size", f"{task['tier'].capitalize()} task"))
    if per_run["inclusive_credits"] is not None:
        steps.append(("Credits per run", _span(per_run["inclusive_credits"])))
    if monthly["runs"] is not None:
        steps.append(("Runs a month", f"x {_fmt(monthly['runs'])}"))
    if monthly["following_month_credits"] is not None:
        once = per_run["planning"]["treatment"] == "separate_once" and per_run["planning"]["credits"]
        steps.append(("Each following month" if once else "Credits a month", _span(monthly["following_month_credits"])))
    if cost:
        steps.append((
            "Money a month" + (" (list price)" if cost["kind"] == "published_list" else ""),
            _money(cost["following_month"], cost["currency"]),
        ))
    if len(steps) < 2:
        return ""
    items = "".join(
        f'<li><span class="label">{_h(label)}</span><strong>{value}</strong></li>' for label, value in steps
    )
    return f'<ol class="flow" aria-label="How the number is built">{items}</ol>'


def _next_actions(result):
    """Ordered follow-ups derived from the state of the forecast; a calculator assigns nobody."""
    per_run, monthly, gaps = result["per_run"], result["monthly"], result["gaps"]
    published, cost, basis = per_run["published_band"], monthly["cost"], per_run["basis"]
    actions = []
    if gaps["task"]:
        actions.append(("Supply the missing task inputs", "; ".join(gaps["task"]) + "."))
    if published and published["stale"]:
        actions.append((
            "Check the current Copilot Credits Guide",
            "The band check is older than 90 days. Open the current edition and record the new check date.",
        ))
    if gaps["monthly"]:
        actions.append(("Add users and runs per month", "; ".join(gaps["monthly"]) + "."))
    elif monthly["confirmed"] is not True:
        actions.append((
            "Confirm the usage volume",
            "Users and runs per month are a planning assumption. Confirm them with the process owner.",
        ))
    if cost and cost["kind"] == "published_list":
        actions.append((
            "Replace the list price with a confirmed Shell rate",
            "Ask the licence owner for the contracted rate, currency, purchase option and scope.",
        ))
    elif not cost and per_run["credits"] is not None and not gaps["monthly"]:
        actions.append((
            "Decide whether you need money",
            "Supply a confirmed Shell rate or accept the published list price to turn credits into money.",
        ))
    if not result["calibration"] and (basis is None or basis["kind"] == "published_band"):
        actions.append((
            "After approval: measure three pilot runs",
            "After separate approval, run the task three times in isolated sessions with permitted "
            + "synthetic data and record each /cost total as a measured basis.",
        ))
    actions.append((
        "Reconcile against billing",
        "After an approved pilot, compare this forecast with the official billing records.",
    ))
    rows = "".join(
        f"<li><div><strong>{_h(action)}</strong>"
        f'<p class="small">Owner: not assigned &#183; First step: {_h(detail)}</p></div></li>'
        for action, detail in actions
    )
    return f'<ol class="actions">{rows}</ol>'


def _usage_line(monthly):
    """'3 users x 4 runs each = 12 runs per month (confirmed)'; None without a monthly figure."""
    if monthly["following_month_credits"] is None:
        return None
    return (
        f"{_fmt(str(monthly['users']))} {'user' if monthly['users'] == 1 else 'users'} x "
        f"{_plural(monthly['runs_per_user_per_month'], 'run')} each = "
        f"{_plural(monthly['runs'], 'run')} per month"
        + (" (confirmed)" if monthly["confirmed"] is True else " (planning assumption)")
    )


def _answer_cards(result):
    """The three headline cards of a forecast with a monthly figure: each month, first year, how firm."""
    per_run, monthly = result["per_run"], result["monthly"]
    basis, planning, cost = per_run["basis"], per_run["planning"], monthly["cost"]
    month_credits = monthly["following_month_credits"]
    usage_line = _usage_line(monthly)
    once = planning["treatment"] == "separate_once" and planning["credits"]
    list_price = bool(cost) and cost["kind"] == "published_list"
    firm_text = FIRMNESS.get(basis["kind"], ("info", "Supplied range"))[1]

    def card(label, big, small):
        return (
            f'<div><span class="label">{_h(label)}</span><span class="big">{big}</span>'
            f'<span class="small">{small}</span></div>'
        )

    if basis["kind"] == "measured":
        firm_small = f"From {_plural(basis['sample_size'], 'measured pilot run')}, before rollout. Not a guarantee."
    elif basis["kind"] == "published_band":
        firm_small = "From Microsoft's published planning figures, before anything has run. Not a guarantee."
    else:
        firm_small = "From the supplied official range, before anything has run. Not a guarantee."
    if per_run["status"] == "predicted_lower_bound":
        firm_small += " Minimums until a pilot bounds the task."
    year_note = "12 months of runs" + (" plus one-time set-up" if once else "")
    month_label = ("Each following month" if once else "Plan for, each month") + (" (list price)" if list_price else "")
    if cost:
        cards = (
            card(month_label, _money(cost["following_month"], cost["currency"]), f"{_span(month_credits)}; {_h(usage_line)}")
            + card("First year", _money(cost["first_year"], cost["currency"]), f"{_span(monthly['first_year_credits'])}; {year_note}")
        )
    else:
        cards = (
            card(month_label, _span(month_credits), _h(usage_line))
            + card("First year", _span(monthly["first_year_credits"]), year_note)
        )
    return cards + card("How firm is this", _h(firm_text), _h(firm_small))


def embed(result):
    """The forecast's headline for one scenario of an assessment or a handbook.

    ``headline`` and the two ``month_*`` texts are plain text for the caller to escape. ``summary``
    (the three cards) and ``detail`` (the chart of what a month could reach, plus notes) are markup
    built here from escaped text; the report shows the first and folds the second.
    ``month_credits`` is the rendered interval an overview chart scales its bars with.
    """
    with localcontext() as context:
        context.prec = 80
        task, per_run, monthly, gaps = result["task"], result["per_run"], result["monthly"], result["gaps"]
        cost = monthly["cost"]
        inclusive, month = per_run["inclusive_credits"], monthly["following_month_credits"]
        size = f"{task['tier'].capitalize()} task" if task["tier"] else "Task size not determined"
        list_price = bool(cost) and cost["kind"] == "published_list"
        money = _money(cost["following_month"], cost["currency"]) if cost and month is not None else None
        notes, detail = [], ""
        if inclusive is None:
            headline = f"{size} - cost not predicted: {'; '.join(gaps['task'][:2]) or 'inputs missing'}"
            body = f"<p><strong>No forecast yet.</strong> Missing: {_h('; '.join(gaps['task']) or 'task inputs')}.</p>"
        elif month is None:
            headline = f"{size} - {_span(inclusive)} per run; monthly volume missing"
            body = (
                f"<p><strong>{_span(inclusive)} per run.</strong> Add the number of users and runs per month "
                "to turn this into a monthly budget.</p>"
            )
        else:
            if money:
                headline = f"{size} - {money} a month" + (" at list price" if list_price else "") + f" ({_span(month)})"
            else:
                headline = f"{size} - {_span(month)} a month; no price applied"
                notes.append("; ".join(gaps["cost"]) or "No price applied")
            chart = _range_chart(result)
            body = f'<div class="answer">{_answer_cards(result)}</div>'
            detail = f"<h4>What a month could cost</h4>\n{chart}" if chart else ""
        if per_run["status"] == "predicted_lower_bound":
            notes.append(f"{per_run['lower_bound_reason']}, so these are minimums, not ranges")
        if notes:
            detail += f'\n<p class="small">{_h(". ".join(notes))}.</p>'
        def shown(interval):
            priced = _cost_of(interval, cost)
            return _money(priced, cost["currency"]) if priced else _span(interval)

        basis, published, planning = per_run["basis"], per_run["published_band"], per_run["planning"]
        # Per run for each task size: this forecast's own range for its size, Microsoft's band for the
        # others, plus the planning that is added to every run. The same rule as the heavier-tier case.
        extra = planning["credits"] if planning["treatment"] == "separate_per_run" else None

        def per_run_for(tier):
            if tier == task["tier"]:
                return inclusive
            low, high = PUBLISHED_BANDS["bands"][tier]
            if extra:
                low += Decimal(extra[0])
                high = None if high is None or extra[1] is None else high + Decimal(extra[1])
            return _render_interval((low, high))

        return {
            # Where the figure comes from, so a report never credits the wrong source.
            "basis": basis["kind"] if basis else None,
            "checked_on": published["checked_on"] if published else None,
            "stale": bool(published and published["stale"]),
            "once": bool(planning["treatment"] == "separate_once" and planning["credits"]),
            "size": task["tier"].capitalize() if task["tier"] else None,
            "runs": _fmt(monthly["runs"]) if monthly["runs"] is not None else None,
            "volume_confirmed": monthly["confirmed"] is True,
            # Expected, with every retry used, one size heavier: money when priced, else credits.
            "what_if": {
                **{key: shown(interval) for key, _label, interval, _run in _what_if(result)},
                **({"year": shown([
                    _render_number(Decimal(month[0]) * 12),
                    None if month[1] is None else _render_number(Decimal(month[1]) * 12),
                ])} if month is not None else {}),
            },
            "year_credits": monthly["first_year_credits"],
            # What the report's sliders start from: the per-run range, the size, the rate and the volume.
            "sim": (
                {
                    "bands": ";".join(
                        f"{low},{high or ''}" for low, high in (per_run_for(tier) for tier in TIERS)
                    ),
                    "tier": TIERS.index(task["tier"]),
                    "rate": cost["rate_per_credit"] if cost else "", "cur": cost["currency"] if cost else "",
                    "users": monthly["users"], "runs": monthly["runs_per_user_per_month"],
                    "runs_text": _fmt(monthly["runs_per_user_per_month"]),
                }
                if month is not None and task["tier"] and monthly["users"] and monthly["runs_per_user_per_month"]
                else None
            ),
            "cost": (
                {"currency": cost["currency"], "month": cost["following_month"], "year": cost["first_year"]}
                if cost and month is not None else None
            ),
            "headline": headline,
            "summary": body,
            "detail": detail.strip(),
            "month_credits": month,
            "month_text": money or (_span(month) if month is not None else None),
            "month_detail": _span(month) if money else "",
            "list_price": list_price,
        }


def combine(items):
    """Add up forecast scenarios for a report's headline: money when all share one currency, else credits.

    ``items`` are ``embed`` results that carry a monthly figure. An open-ended scenario makes the
    total open-ended. The caller states the assumption that the scenarios share no runs.
    ``runs_year_text`` is twelve months of runs without any one-time set-up: what sliders recalculate.
    """
    with localcontext() as context:
        context.prec = 80

        def add(intervals):
            low = sum((Decimal(interval[0]) for interval in intervals), Decimal(0))
            if any(interval[1] is None for interval in intervals):
                return [_render_number(low), None]
            return [_render_number(low), _render_number(sum((Decimal(interval[1]) for interval in intervals), Decimal(0)))]

        def twelve(interval):
            return [
                _render_number(Decimal(interval[0]) * 12),
                None if interval[1] is None else _render_number(Decimal(interval[1]) * 12),
            ]

        month = add([item["month_credits"] for item in items])
        year = add([item["year_credits"] for item in items])
        once = any(item["once"] for item in items)
        currencies = {item["cost"]["currency"] if item["cost"] else None for item in items}
        if len(currencies) == 1 and None not in currencies:
            currency = currencies.pop()
            money_month = add([item["cost"]["month"] for item in items])
            return {
                "once": once,
                "runs_year_text": _money(twelve(money_month), currency),
                "month_text": _money(money_month, currency),
                "year_text": _money(add([item["cost"]["year"] for item in items]), currency),
                "month_detail": _span(month),
                "year_detail": _span(year),
                "list_price": all(item["list_price"] for item in items),
            }
        return {
            "once": once, "runs_year_text": _span(twelve(month)),
            "month_text": _span(month), "year_text": _span(year), "month_detail": "", "year_detail": "",
            "list_price": False,
        }


@lru_cache(maxsize=1)
def _kit():
    """Load the report kit shipped next to this script: page frame, style sheet and logo.

    Only the HTML brief needs it; the JSON forecast keeps working without it.
    """
    path = Path(__file__).resolve().with_name("report_kit.py")
    if not path.is_file():
        raise ValueError("report_kit.py must sit next to credit_forecast.py to render the brief")
    spec = importlib.util.spec_from_file_location("report_kit", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def render_brief(result):
    """Render the forecast as a static, self-contained HTML brief (no scripts, no resources)."""
    with localcontext() as context:
        context.prec = 80
        return _render_brief(result)


def _render_brief(result):
    task, per_run, monthly = result["task"], result["per_run"], result["monthly"]
    gaps, assumptions = result["gaps"], result["assumptions"]
    basis, published, planning = per_run["basis"], per_run["published_band"], per_run["planning"]
    cost = monthly["cost"]
    status_text, status_class = STATUS[per_run["status"]]
    title = f"Cost forecast before deployment: {result['scenario']}"
    tier = task["tier"]
    credits = per_run["credits"]
    inclusive = per_run["inclusive_credits"]
    runs = monthly["runs"]
    blocking = (
        [f"Per run: {gap}" for gap in gaps["task"]]
        + [f"Monthly volume: {gap}" for gap in gaps["monthly"]]
        + [f"Money: {gap}" for gap in gaps["cost"]]
    )
    details_missing = gaps["details"]

    # Headline answer.
    if credits is None:
        answer_left = (
            '<div><span class="label">Credits per run</span><span class="big">Not predicted yet</span>'
            f'<span class="small">{_h("; ".join(gaps["task"][:2]) or "Inputs missing")}</span></div>'
        )
    else:
        basis_line = _h(basis["label"]) + (
            f"; {_h(basis['source'])}, guide check attested {_h(basis['as_of'])}" if basis["kind"] == "published_band"
            else f"; {_h(basis['source'])}, {_h(basis['as_of'])}"
        )
        if planning["treatment"] == "separate_per_run":
            basis_line += f"; execution {_span(credits)} plus planning per run {_span(planning['credits'])}"
        tier_badge = f' <span class="tag tier">{_h(tier.capitalize())} task</span>' if tier else ""
        answer_left = (
            f'<div><span class="label">Credits per run{tier_badge}</span>'
            f'<span class="big">{_span(inclusive)}</span><span class="small">{basis_line}</span></div>'
        )
    usage_line = _usage_line(monthly)
    if usage_line:
        money_line = (
            f"<br>{_money(cost['following_month'], cost['currency'])} per month at "
            f"{_fmt(cost['rate_per_credit'])} {_h(cost['currency'])} per credit"
            + (" (list price)" if cost["kind"] == "published_list" else "")
            if cost else ""
        )
        answer_right = (
            '<div><span class="label">Credits per month</span>'
            f'<span class="big">{_span(monthly["following_month_credits"])}</span>'
            f'<span class="small">{_h(usage_line)}{money_line}</span></div>'
        )
    else:
        answer_right = (
            '<div><span class="label">Credits per month</span><span class="big">Not predicted</span>'
            f'<span class="small">{_h("; ".join(gaps["monthly"][:2]) or "Usage missing")}</span></div>'
        )

    # Why this tier.
    why = ""
    if tier:
        why = (
            f"<p>The highest tier triggered by any signal decides the band. Here that is "
            f"<strong>{_h(tier)}</strong>. The four thresholds are Shell Impact MatchMaker's planning "
            "heuristic, deliberately conservative; Microsoft publishes the task descriptions above, not "
            "these numbers. Dispute any signal that does not fit the task.</p>" + _signal_table(task)
        )
    else:
        why = f"<p>{_h('; '.join(gap for gap in gaps['task'] if 'signal' in gap) or 'Complexity signals missing')}.</p>"

    # Measured against published.
    measured_note = ""
    if basis and basis["kind"] != "published_band" and published:
        measured_note = (
            f"<p>Your measured runs sit <strong>{_h(basis.get('against_published_band'))}</strong> for a "
            f"{_h(tier)} task ({_span(published['range'])}). The measured range drives this forecast; the "
            "published band is the reference.</p>"
        )
    reference = per_run["reference_basis"]
    if reference:
        position = (
            f" They sit <strong>{_h(reference['against_published_band'])}</strong>."
            if reference.get("against_published_band") else ""
        )
        measured_note += (
            f"<p>Supplied observations ({_span(reference['range'])}, {_h(reference['source'])}, "
            f"{_h(reference['as_of'])}) are shown for reference only and do not drive this forecast: "
            f"{_h('; '.join(reference['not_used_because']))}.{position}</p>"
        )

    # Money and purchasing.
    if cost:
        p3 = ""
        if cost["kind"] == "published_list":
            share = cost["first_year_share_of_prepurchase_tier_1_percent"]
            words = {"below": "below", "crosses": "around", "reaches": "at or above"}[cost["first_year_against_prepurchase_tier_1"]]
            p3 = (
                f"This task alone is {_span(_percent(share), 'percent')} of the first pre-purchase plan tier "
                f"({_fmt(cost['prepurchase_tier_1_credits'])} credits a year, 5 percent discount in the same guide "
                f"edition), so {words} that tier on its own. The purchase option depends on tenant-wide pooled "
                "consumption across all Copilot experiences, not on this task."
            )
        money_html = _rows((
            ("Rate", f"{_fmt(cost['rate_per_credit'])} {_h(cost['currency'])} per credit"),
            ("Purchase option", _h(cost["purchase_option"])),
            ("Scope", _h(cost["scope"])),
            ("Source", f"{_h(cost['source'])}, {_h(cost['as_of'])}"),
            ("First month", _money(cost["first_month"], cost["currency"])),
            ("Each following month", _money(cost["following_month"], cost["currency"])),
            ("First year", _money(cost["first_year"], cost["currency"])),
        )) + f"<p>{_h(p3)}</p>"
    else:
        money_html = f"<p>Money not estimated: {_h('; '.join(gaps['cost']) or 'price missing')}.</p>"

    # Assumptions: the task as planned.
    tools = task["tools"]
    planning_text = _h(PLANNING_TEXT[planning["treatment"]])
    if planning["credits"]:
        planning_text += (
            f" {_span(planning['credits'])}"
            + (f" x {_h(planning['count'])}" if planning.get("count") else "")
            + f"; {_h(planning.get('source'))}, {_h(planning.get('as_of'))}."
        )
    drivers = _rows((
        ("Task", _h(task["summary"])),
        ("Model", _h(task["model"])),
        ("Sources read", _h(task["sources"])),
        ("Outputs produced", _h(task["outputs"])),
        ("Tools and actions", _items(tools) if tools else _h(None)),
        ("Retries / revisions allowed", f"{_h(task['max_retries'])} / {_h(task['max_revisions'])}"),
        ("Planning or set-up", planning_text),
        ("Usage", _h(usage_line) if usage_line else _h("; ".join(gaps["monthly"]) or None)),
    ))
    actions_note = (
        "<p class=\"note\">Every tool that sends, schedules, moves, shares or changes something needs its own "
        "approval at run time. This forecast does not grant it.</p>"
    )

    # Validation plan.
    calibration = result["calibration"]
    if calibration:
        validation = _rows((
            ("Forecast issued", _h(calibration["forecast_issued_on"])),
            ("Observed as of", _h(calibration["observed_as_of"])),
            ("Forecast range", _span(calibration["forecast"])),
            ("Observed runs", _h(calibration["sample_size"])),
            ("Within / below / above range", (
                f"{_h(calibration['within_range'])} / {_h(calibration['below_range'])} / "
                f"{_h(calibration['above_range'])}"
            )),
            ("Largest overestimate / underestimate", (
                f"{_fmt(calibration['max_overestimate'])} / {_fmt(calibration['max_underestimate'])} credits"
            )),
            ("Source", _h(calibration["source"])),
        )) + f"<p class=\"note\">{_h(calibration['disclaimer'])}</p>"
    else:
        validation = (
            f"<p>{_h('; '.join(gaps['calibration']))}. To tighten this forecast: run the task three times in "
            "separate, approved pilot sessions with permitted synthetic data, type /cost after each run, record "
            "the totals here as a measured basis, and compare them with this prediction.</p>"
        )

    benchmark = result["benchmark"]
    benchmark_html = ""
    if benchmark:
        benchmark_html = (
            f"<p><strong>{_span(benchmark['monthly_credits'])} per month</strong> for "
            f"{_h(benchmark['users'])} users: {_span(benchmark['credits_per_user_day'], 'credits per user per day')} "
            f"x {_h(benchmark['days_per_month'])} working days.</p>"
            f"<p>{_h(benchmark['source'])}, {_h(benchmark['as_of'])}. {_h(benchmark['assumptions'])}. "
            f"{_h(benchmark['disclaimer'])}</p>"
        )

    published_html = ""
    if published:
        published_html = (
            f"<p class=\"small\">{_h(published['edition'])}, section {_h(published['section'])} "
            f"({_h(published['locator'])}), guide check attested {_h(published['checked_on'])}"
            + (" - re-check advised" if published["stale"] else "")
            + f". Microsoft's own wording: \"{_h(published['disclaimer'])}\" "
            "Microsoft's interactive Credit Estimator showed tighter per-prompt bands at the check date "
            "(300 to 500 medium, 500 or more heavy); this brief uses the guide.</p>"
        )

    machine = html.escape(json.dumps(result, indent=2, ensure_ascii=True), quote=True)

    # --- Cost before deployment, in the rich-html-report spine and components ---------------
    once = planning["treatment"] == "separate_once" and planning["credits"]
    month_credits = monthly["following_month_credits"]
    list_price = bool(cost) and cost["kind"] == "published_list"
    firm_class, firm_text = FIRMNESS.get(basis["kind"], ("info", "Supplied range")) if basis else ("blocked", "Not predicted")

    # 01 In short: money first, how firm it is, what a month could reach, how the number is built.
    if credits is not None and month_credits is not None:
        if cost:
            lead = (
                f"Before deployment, plan for <strong>{_money(cost['following_month'], cost['currency'])} a month"
                f"</strong> and {_money(cost['first_year'], cost['currency'])} in the first year"
                + (" at list price" if list_price else "")
                + f". That is {_plural(runs, 'run')} a month at {_span(inclusive)} each."
            )
        else:
            lead = (
                f"Before deployment, plan for <strong>{_span(month_credits)} a month</strong> and "
                f"{_span(monthly['first_year_credits'])} in the first year: {_plural(runs, 'run')} a month at "
                f"{_span(inclusive)} each. No price was supplied, so there is no money figure yet."
            )
        if once:
            lead += " The first month also carries the one-time set-up."
    elif credits is not None:
        lead = (
            f"Each run is expected to use <strong>{_span(inclusive)}</strong>. Add the number of users and runs per "
            "month to turn this into a monthly budget."
        )
    else:
        missing = len(gaps["task"])
        lead = (
            f"No forecast yet: {_plural(missing, 'input')} {'is' if missing == 1 else 'are'} missing. "
            f"{'It is' if missing == 1 else 'They are'} listed under risks and blockers."
        )
    if per_run["status"] == "predicted_lower_bound":
        lead += f" {_h(per_run['lower_bound_reason'])}, so these are minimums, not ranges."

    if credits is not None and month_credits is not None:
        cards = _answer_cards(result)
        chart = _range_chart(result)
        in_short_body = (
            f'<div class="answer">{cards}</div>\n'
            + (f"<h3>What a month could cost</h3>\n{chart}\n" if chart else "")
            + f"<h3>How the number is built</h3>\n{_flow(result)}"
        )
    else:
        in_short_body = f'<div class="answer">{answer_left}{answer_right}</div>\n{_flow(result)}'
    in_short = (
        f'<div class="verdict"><p><span class="tag {status_class}">{_h(status_text)}</span> {lead}</p></div>\n'
        f"{in_short_body}\n{_upfront(result)}"
    )

    # 02 Where things stand: the task and what the forecast rests on, as two fact cards.
    size_line = (
        f"Task size: {tier} on Microsoft's scale of light, medium and heavy." if tier
        else "Task size: not determined yet."
    )
    task_points = [
        _h(task["summary"]),
        _h(usage_line) if usage_line else _h("; ".join(gaps["monthly"]) or "Usage not supplied"),
        _h(size_line),
    ]
    if credits is None:
        rests = [_h("; ".join(gaps["task"][:2]) or "No basis yet")]
    elif basis["kind"] == "published_band":
        rests = [f"Microsoft's published planning figures, checked {_h(basis['as_of'])}."]
    elif basis["kind"] == "measured":
        rests = [f"{_plural(basis['sample_size'], 'measured pilot run')}, {_h(basis['as_of'])}."]
    else:
        rests = [f"The supplied official range, {_h(basis['as_of'])}."]
    if cost:
        rests.append(
            f"Price: {_fmt(cost['rate_per_credit'])} {_h(cost['currency'])} per credit"
            + (", Microsoft list price, not a Shell rate." if list_price else f"; {_h(cost['source'])}.")
        )
    else:
        rests.append(_h("; ".join(gaps["cost"])) + "." if gaps["cost"] else "No price supplied: the figures are in credits only.")
    rests.append("Nothing has run: no credits spent, no tenant contacted.")
    standing = (
        '<div class="grid g2">'
        f'<div class="panel"><h3>The task</h3>{_items(task_points, escape=False)}</div>'
        f'<div class="panel"><h3>What the forecast rests on</h3>{_items(rests, escape=False)}</div>'
        "</div>\n"
        + _more("The task as planned: model, sources, tools and limits", f"{drivers}{actions_note}{published_html}")
    )

    # 03 Findings: each figure with its evidence and how firm it is.
    def finding(name, evidence, tag_class, tag_text):
        return (
            f"<tr><td>{name}</td><td>{evidence}</td>"
            f'<td class="nowrap"><span class="tag {tag_class}">{_h(tag_text)}</span></td></tr>'
        )

    rows = []
    if inclusive is None:
        rows.append(finding("Credits per run: not predicted", _h("; ".join(gaps["task"])), "blocked", "Blocked"))
    else:
        rows.append(finding(f"Credits per run: <strong>{_span(inclusive)}</strong>", basis_line, firm_class, firm_text))
    volume = ("", "Confirmed volume") if monthly["confirmed"] is True else ("partial", "Assumed volume")
    if month_credits is None:
        rows.append(finding("Credits per month: not predicted", _h("; ".join(gaps["monthly"] or gaps["task"])), "blocked", "Blocked"))
    else:
        rows.append(finding(
            f"{'Each following month' if once else 'Credits per month'}: <strong>{_span(month_credits)}</strong>",
            _h(usage_line), *volume,
        ))
        if once:
            rows.append(finding(
                f"First month: <strong>{_span(monthly['first_month_credits'])}</strong>",
                _h(f"{_plural(runs, 'run')} plus one-time set-up {_span(planning['credits'])} x {planning['count']}"), *volume,
            ))
        rows.append(finding(
            f"First year: <strong>{_span(monthly['first_year_credits'])}</strong>",
            _h("12 months of runs" + (" plus one-time set-up" if once else "")), *volume,
        ))
    if cost:
        rows.append(finding(
            f"Money: <strong>{_money(cost['following_month'], cost['currency'])}</strong> a month, "
            f"{_money(cost['first_year'], cost['currency'])} in the first year",
            f"{_fmt(cost['rate_per_credit'])} {_h(cost['currency'])} per credit; {_h(cost['source'])}, {_h(cost['as_of'])}. "
            "Credits only; licences excluded.",
            "partial" if list_price else "", "List price" if list_price else "Confirmed rate",
        ))
    else:
        rows.append(finding("Money: not estimated", _h("; ".join(gaps["cost"]) or "No price supplied"), "none", "Not estimated"))
    findings = (
        '<div class="table-wrap"><table><thead><tr><th>Finding</th><th>Evidence</th><th>How firm</th></tr></thead>'
        f"<tbody>{''.join(rows)}</tbody></table></div>\n"
        + (f"{measured_note}\n" if measured_note else "")
        + _more("Why this task size: Microsoft's task ladder and the signals", f"{_ladder(tier)}\n{why}")
        + "\n" + _more("Money and purchasing", money_html)
    )

    # 04 Decisions and commitments: a forecast decides nothing, and says so in the template's table.
    decisions = (
        '<div class="table-wrap"><table><thead><tr><th>Decision or commitment</th><th>Owner</th><th>Due</th></tr></thead>'
        "<tbody><tr><td>None recorded. This forecast approves no run, budget or purchase: each run, credit spend, "
        "purchase or tenant access needs its own approval.</td><td>Not assigned</td>"
        '<td class="nowrap"><span class="tag none">No date</span></td></tr></tbody></table></div>'
    )

    # 05 Risks and blockers: what blocks a figure, what argues against it and what could raise the cost.
    def risk_table(items):
        return (
            '<div class="table-wrap"><table><thead><tr><th>Item</th><th>Status</th><th>Path forward</th></tr></thead><tbody>'
            + "".join(
                f'<tr><td>{item}</td><td class="nowrap"><span class="tag {tag}">{_h(label)}</span></td><td>{_h(path)}</td></tr>'
                for item, tag, label, path in items
            )
            + "</tbody></table></div>"
        )

    def limit_table(items):
        return (
            '<div class="table-wrap"><table><thead><tr><th>Item</th><th>Status</th></tr></thead><tbody>'
            + "".join(
                f'<tr><td>{_h(item)}</td><td class="nowrap"><span class="tag {tag}">{_h(label)}</span></td></tr>'
                for item, tag, label in items
            )
            + "</tbody></table></div>"
        )

    risk_rows = [
        (_h(gap), "blocked", "Open, blocks a figure", "Supply this input and run the forecast again.") for gap in blocking
    ]
    missed = bool(calibration and (calibration["below_range"] or calibration["above_range"]))
    if missed:
        count = calibration["below_range"] + calibration["above_range"]
        largest = [
            f"largest {word} {_fmt(calibration[key])} credits"
            for key, word in (("max_underestimate", "underestimate"), ("max_overestimate", "overestimate"))
            if calibration[key]
        ]
        risk_rows.append((
            _h(
                f"The forecast of {calibration['forecast_issued_on']} ({_span(calibration['forecast'])}) missed "
                f"{count} of {calibration['sample_size']} observed runs: {calibration['above_range']} above, "
                f"{calibration['below_range']} below" + (f"; {', '.join(largest)}" if largest else "") + "."
            ),
            "partial", "Open, check the estimate", "Re-issue the forecast from the observed runs.",
        ))
    paths = {
        "retries": "Keep the retry limit low; the pilot shows how often runs retry.",
        "heavier": "Measure three pilot runs before rollout; they show the real size.",
    }
    for key, label, interval, run in _what_if(result)[1:]:
        money = _cost_of(interval, cost)
        risk_rows.append((
            f"{_h(label)}: {_span(run)} per run, {_span(interval)} a month"
            + (f" ({_money(money, cost['currency'])})" if money else ""),
            "partial", "Open, path known", paths[key],
        ))
    if blocking:
        risks = ""
    elif missed:
        risks = "<p>Nothing blocks the figures, but observed runs disagree with the forecast.</p>\n"
    elif risk_rows:
        risks = "<p>Nothing blocks the figures. These could still raise the cost:</p>\n"
    else:
        risks = "<p>Nothing blocks the figures.</p>"
    if risk_rows:
        risks += risk_table(risk_rows)
    open_rows = (
        [(item, "partial", "Assumption: confirm it") for item in assumptions]
        + [(item, "none", "Accepted limit") for item in result["warnings"]]
    )
    if open_rows:
        risks += "\n" + _more(("1 assumption or limit" if len(open_rows) == 1 else f"{len(open_rows)} assumptions and limits") + " behind the figures", limit_table(open_rows))
    if calibration or any(gap != "No independent completed-run comparison supplied" for gap in gaps["calibration"]):
        risks += "\n" + _more("Forecast against observed runs", validation)

    sections = [
        ("In short", "In short", in_short),
        ("Where things stand", "Where things stand", standing),
        ("Findings", "Findings", findings),
    ]
    if benchmark_html:
        sections.append(("Team reference", "Team-level reference, not this task", benchmark_html))
    sections += [
        ("Decisions", "Decisions and commitments", decisions),
        ("Risks", "Risks and blockers", risks),
    ]
    if details_missing:
        sections.append(("Open questions", "Open questions", (
            '<p class="sub">Missing details (do not block the figures). They sit with whoever describes the task.</p>'
            f'<div class="panel">{_items(details_missing)}</div>'
        )))
    sections.append(("Next actions", "Next actions", _next_actions(result)))
    return _kit().page(
        title=title,
        heading=result["scenario"],
        doc_type="Cost forecast before deployment",
        standfirst="What this Cowork task is expected to cost, worked out before anyone runs it.",
        classification="Not specified - confirm before distribution",
        facts=(
            ("As of", result["as_of"]),
            ("Forecast status", status_text),
            ("Calculator", CALCULATOR_VERSION),
        ),
        sections=sections,
        method=(
            f"Calculated offline by the credit forecast calculator {CALCULATOR_VERSION} from the inputs listed "
            "under the task as planned. No task was run, no credits were spent and no tenant was contacted."
        ),
        tail=f"<details>\n<summary>Machine-readable result (JSON)</summary>\n<pre>{machine}</pre>\n</details>\n",
    )


# --- CLI -----------------------------------------------------------------------------


def _reject_constant(_value):
    raise ValueError("JSON must not contain NaN or Infinity")


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("JSON must not contain duplicate object keys")
        result[key] = value
    return result


def main(argv=None):
    args = sys.argv[1:] if argv is None else list(argv)
    if args not in ([], ["--html"]):
        print("usage: credit_forecast.py [--html] < input.json", file=sys.stderr)
        return 2
    try:
        raw = sys.stdin.buffer.read(4_000_001).decode("utf-8-sig")
        if len(raw) > 1_000_000:
            raise ValueError("JSON input exceeds 1000000 characters")
        data = json.loads(
            raw, parse_float=Decimal, parse_constant=_reject_constant, object_pairs_hook=_unique_pairs
        )
        result = estimate(data)
    except RecursionError:
        print("FORECAST ERROR: JSON input is nested too deeply", file=sys.stderr)
        return 2
    except (ValueError, TypeError, InvalidOperation) as error:
        print(f"FORECAST ERROR: {error}", file=sys.stderr)
        return 2
    if args:
        try:
            brief = render_brief(result)
        except (ValueError, TypeError, InvalidOperation) as error:
            print(f"FORECAST ERROR: the brief could not be rendered: {error}", file=sys.stderr)
            return 2
        sys.stdout.buffer.write(brief.encode("utf-8"))  # The page declares UTF-8 whatever the console uses.
    else:
        json.dump(result, sys.stdout, indent=2, ensure_ascii=True)
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())

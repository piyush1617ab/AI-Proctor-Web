"""Session integrity / trust score computation."""
from collections import Counter

import config


def compute_trust_score(events: list[dict], mode: str = "interview") -> dict:
    """Compute a 0-100 integrity score and breakdown from session events.

    In ``interview`` mode, ``POSSIBLE_TALKING`` is not penalized because candidates
    are expected to speak during live interviews.
    """
    counts = {"HIGH": 0, "MEDIUM": 0, "LOW": 0, "INFO": 0}
    breakdown: Counter[str] = Counter()
    penalty = 0

    for event in events:
        etype = str(event.get("event_type", "UNKNOWN"))
        sev = str(event.get("severity") or config.SEVERITY.get(etype, "INFO")).upper()
        if mode == "interview" and etype == "POSSIBLE_TALKING":
            sev = "INFO"
        if sev not in counts:
            sev = "INFO"
        counts[sev] += 1
        breakdown[etype] += 1
        penalty += config.TRUST_SCORE_WEIGHTS.get(sev, 0)

    score = max(0, 100 - penalty)
    if score >= 80:
        verdict = "HIGH_INTEGRITY"
    elif score >= 50:
        verdict = "REVIEW_RECOMMENDED"
    else:
        verdict = "FLAGGED"

    return {
        "score": score,
        "verdict": verdict,
        "counts": counts,
        "total_events": len(events),
        "breakdown": dict(breakdown),
    }

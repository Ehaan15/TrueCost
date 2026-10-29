"""
Turns a FlipSearchResult into the plain-English sentence the spec asks for
("Option A wins unless the tenant exits before year four, at which point B
wins."). No calculation happens here - only formatting of numbers that
sensitivity.py already computed.
"""
from .sensitivity import FlipSearchResult, SensitivityParam


def render_flip_summary(result: FlipSearchResult, param: SensitivityParam) -> str:
    lo, hi = result.checked_range

    if not result.flips:
        # rows may be empty (nothing rankable) or non-empty (one leader
        # throughout) - result.note already distinguishes these.
        return result.note

    if len(result.flips) == 1:
        f = result.flips[0]
        return (
            f"{f.from_leader_id} wins unless {param.name} reaches "
            f"{f.param_value} {param.unit}, at which point {f.to_leader_id} wins."
        )

    lines = [result.note]
    for f in result.flips:
        lines.append(f"  - at {param.name} = {f.param_value} {param.unit}: {f.from_leader_id} -> {f.to_leader_id}")
    return "\n".join(lines)

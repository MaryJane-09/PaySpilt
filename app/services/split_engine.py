from dataclasses import dataclass


@dataclass(frozen=True)
class RuleInput:
    rule_id: str
    rule_type: str  # "fixed" or "percentage"
    priority: int
    amount: int | None = None  # kobo, for fixed rules
    basis_points: int | None = None  # for percentage rules


@dataclass(frozen=True)
class Allocation:
    rule_id: str
    amount: int
    available_kobo: int
    status: str  # "allocated" or "skipped"


def allocate_percentages(income: int, basis_points: list[int]) -> list[int]:
    total_bp = sum(basis_points)
    target = income * total_bp // 10_000
    parts = [income * bp // 10_000 for bp in basis_points]
    leftover = target - sum(parts)
    order = sorted(
        range(len(basis_points)),
        key=lambda i: (-(income * basis_points[i] % 10_000), i),
    )
    for i in order[:leftover]:
        parts[i] += 1
    return parts


def plan_split(income: int, rules: list[RuleInput]) -> tuple[list[Allocation], int]:
    if income <= 0:
        raise ValueError("Income must be a positive number of kobo")

    # Python's sort is stable, so equal priorities preserve the caller's
    # creation-time order (the runner queries rules in that order).
    ordered = sorted(rules, key=lambda r: r.priority)
    pct_rules = [r for r in ordered if r.rule_type == "percentage"]
    pct_amounts = dict(
        zip(
            (r.rule_id for r in pct_rules),
            allocate_percentages(income, [r.basis_points for r in pct_rules]),
        )
    )

    remaining = income
    result = []
    for rule in ordered:
        amount = rule.amount if rule.rule_type == "fixed" else pct_amounts[rule.rule_id]
        available = remaining
        if amount <= 0 or amount > remaining:
            result.append(Allocation(rule.rule_id, amount, available, "skipped"))
        else:
            remaining -= amount
            result.append(Allocation(rule.rule_id, amount, available, "allocated"))
    return result, remaining

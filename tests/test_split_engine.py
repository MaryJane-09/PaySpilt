from app.services.split_engine import RuleInput, allocate_percentages, plan_split


def test_brief_example():
    rules = [
        RuleInput("tenpercent", "percentage", 1, basis_points=1000),
        RuleInput("mother", "fixed", 2, amount=10_000_000),
        RuleInput("brother", "fixed", 3, amount=5_000_000),
        RuleInput("savings", "fixed", 4, amount=20_000_000),
    ]
    allocations, remaining = plan_split(60_000_000, rules)
    amounts = {a.rule_id: a.amount for a in allocations}
    assert amounts == {
        "tenpercent": 6_000_000,
        "mother": 10_000_000,
        "brother": 5_000_000,
        "savings": 20_000_000,
    }
    assert remaining == 19_000_000


def test_nothing_is_lost_or_created():
    rules = [RuleInput(str(i), "percentage", i, basis_points=3333) for i in range(3)]
    for income in (1, 7, 100, 999_999, 60_000_001):
        allocations, remaining = plan_split(income, rules)
        paid = sum(a.amount for a in allocations if a.status == "allocated")
        assert paid + remaining == income


def test_leftover_kobo_goes_to_largest_remainder():
    assert allocate_percentages(1, [5000, 5000]) == [1, 0]


def test_over_allocation_skips_what_does_not_fit():
    rules = [
        RuleInput("first", "fixed", 1, amount=70),
        RuleInput("second", "fixed", 2, amount=50),
    ]
    allocations, remaining = plan_split(100, rules)
    assert [(a.rule_id, a.status) for a in allocations] == [
        ("first", "allocated"),
        ("second", "skipped"),
    ]
    assert remaining == 30


def test_same_input_gives_same_output():
    rules = [RuleInput(str(i), "percentage", 1, basis_points=3333) for i in range(3)]
    assert plan_split(1001, rules) == plan_split(1001, rules)
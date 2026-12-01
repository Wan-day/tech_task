from dataclasses import replace
from decimal import Decimal

from desk.money import gbp
from desk.restock import DEFAULT_MODEL, Action, RestockError, SoldOut, Suggestion, suggest


def sold_out(**overrides: object) -> SoldOut:
    base = SoldOut(
        sold_out_id="SO-1",
        merchant_id="M1",
        size_band="A",
        do_not_contact=False,
        schedule_active=False,
        connect_chance=Decimal("0.84"),
    )
    return replace(base, **overrides)  # type: ignore[arg-type]


def ok(result: Suggestion | RestockError) -> Suggestion:
    assert isinstance(result, Suggestion), result
    return result


def test_rep_cost_per_task_is_12_minutes_of_the_hourly_rate() -> None:
    assert DEFAULT_MODEL.rep_cost_per_task() == gbp(500)


def test_call_when_expected_value_beats_rep_time() -> None:
    s = ok(suggest(sold_out()))
    # 2315p x 0.84 = 1944.6 -> 1945p, less 500p
    assert s.action is Action.CALL
    assert s.expected_net == gbp(1445)
    assert s.value_if_connected == gbp(2315)
    assert "£14" in s.reason


def test_not_worth_a_call_for_small_merchants() -> None:
    # 225p x 0.57 = 128p, less 500p
    s = ok(suggest(sold_out(size_band="D", connect_chance=Decimal("0.57"))))
    assert s.action is Action.NOT_WORTH_A_CALL
    assert s.expected_net == gbp(-372)


def test_email_when_valuable_but_rarely_picks_up() -> None:
    # 2315p x 0.2 = 463p, less 500p: a call loses, but a connected call would pay
    s = ok(suggest(sold_out(connect_chance=Decimal("0.2"))))
    assert s.action is Action.EMAIL


def test_low_pick_up_and_low_value_is_not_worth_it() -> None:
    # Connected value 442p is below 500p rep time, so email does not help either
    s = ok(suggest(sold_out(size_band="C", connect_chance=Decimal("0.3"))))
    assert s.action is Action.NOT_WORTH_A_CALL


def test_schedule_means_skip() -> None:
    s = ok(suggest(sold_out(schedule_active=True)))
    assert s.action is Action.SKIP_AUTOMATED
    assert s.expected_net is None


def test_do_not_contact_wins_over_everything() -> None:
    s = ok(suggest(sold_out(do_not_contact=True, schedule_active=True)))
    assert s.action is Action.DO_NOT_CONTACT


def test_paused_after_failed_attempts() -> None:
    assert ok(suggest(sold_out(failed_attempts=2))).action is Action.CALL
    s = ok(suggest(sold_out(failed_attempts=3)))
    assert s.action is Action.DO_NOT_CONTACT
    assert "3 failed attempts" in s.reason


def test_bad_inputs_are_errors() -> None:
    assert isinstance(suggest(sold_out(size_band="E")), RestockError)
    assert isinstance(suggest(sold_out(connect_chance=Decimal("1.2"))), RestockError)


def test_rep_cost_is_the_lever() -> None:
    free_time = replace(DEFAULT_MODEL, rep_cost_per_hour=gbp(0))
    s = ok(suggest(sold_out(size_band="D", connect_chance=Decimal("0.57")), free_time))
    assert s.action is Action.CALL

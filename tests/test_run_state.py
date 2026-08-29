from bricklink_cart.models import (
    STATUS_ADDED,
    STATUS_FAILED,
    STATUS_NO_OFFERS,
    STATUS_PARTIAL,
    ItemResult,
    WantedItem,
)
from bricklink_cart.state import RunState, default_state_path

ITEM = WantedItem("3001", 5, 6, "Brick 2 x 4", "Red")
OTHER_COLOUR = WantedItem("3001", 7, 6, "Brick 2 x 4", "Blue")


def state(tmp_path):
    return RunState.load(tmp_path / "state.json")


def test_nothing_is_skipped_on_a_first_run(tmp_path):
    assert state(tmp_path).skip_reason(ITEM) == ""


def test_an_added_part_is_not_ordered_twice(tmp_path):
    run = state(tmp_path)
    run.record(ItemResult(ITEM, STATUS_ADDED, 6), clicked=True)
    assert "already added" in run.skip_reason(ITEM)
    assert run.skip_reason(OTHER_COLOUR) == "", "colours are tracked separately"


def test_a_partial_add_reports_what_is_already_there(tmp_path):
    run = state(tmp_path)
    run.record(ItemResult(ITEM, STATUS_PARTIAL, 4), clicked=True)
    assert "4 of 6 already added" in run.skip_reason(ITEM)


def test_an_unconfirmed_click_is_not_repeated_by_default(tmp_path):
    run = state(tmp_path)
    run.record(ItemResult(ITEM, STATUS_FAILED, 0, message="could not confirm"), clicked=True)
    assert "could not confirm it" in run.skip_reason(ITEM)
    assert run.skip_reason(ITEM, retry_failed=True) == ""


def test_a_part_that_was_never_clicked_is_retried(tmp_path):
    run = state(tmp_path)
    run.record(ItemResult(ITEM, STATUS_NO_OFFERS, 0), clicked=False)
    assert run.skip_reason(ITEM) == ""


def test_state_survives_a_restart(tmp_path):
    run = state(tmp_path)
    run.record(ItemResult(ITEM, STATUS_ADDED, 6), clicked=True)
    run.save()
    assert "already added" in RunState.load(tmp_path / "state.json").skip_reason(ITEM)


def test_disabled_state_never_skips(tmp_path):
    run = RunState.load(tmp_path / "state.json", enabled=False)
    run.record(ItemResult(ITEM, STATUS_ADDED, 6), clicked=True)
    assert run.skip_reason(ITEM) == ""


def test_corrupt_state_file_is_ignored(tmp_path):
    (tmp_path / "state.json").write_text("{not json", encoding="utf-8")
    assert RunState.load(tmp_path / "state.json").skip_reason(ITEM) == ""


def test_default_path_is_named_after_the_csv():
    assert default_state_path("/somewhere/lego_namen.csv").name == "lego_namen.json"

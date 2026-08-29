from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from bricklink_cart.cli import build_parser, main

SAMPLE = str(Path(__file__).resolve().parents[1] / "examples" / "lego_namen.csv")


def test_check_summarises_the_file(capsys):
    assert main(["check", SAMPLE]) == 0
    out = capsys.readouterr().out
    assert "43 part/colour combinations, 332 pieces" in out
    assert "matches what was parsed" in out


def test_check_verbose_lists_parts(capsys):
    main(["check", SAMPLE, "-v"])
    assert "6x Red Brick 2 x 4 (3001, BLColorId 5)" in capsys.readouterr().out


def test_urls_are_filtered_by_colour_and_condition(capsys):
    assert main(["urls", SAMPLE, "--limit", "2"]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 2
    assert "C=7" in lines[0] and "%22cond%22%3A%22N%22" in lines[0]


def test_only_filters_to_one_part(capsys):
    main(["urls", SAMPLE, "--only", "3001"])
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 3, "3001 exists in three colours"


def test_wanted_writes_uploadable_xml(tmp_path, capsys):
    target = tmp_path / "wanted.xml"
    assert main(["wanted", SAMPLE, "-o", str(target)]) == 0
    root = ET.fromstring(target.read_text(encoding="utf-8"))
    assert len(root) == 43
    assert sum(int(node.findtext("MINQTY")) for node in root) == 332
    assert "upload it at" in capsys.readouterr().out


def test_colors_lists_the_seed_table(capsys):
    assert main(["colors"]) == 0
    out = capsys.readouterr().out
    assert "5  Red" in out
    assert "catalogColors.asp" in out


def test_a_broken_csv_fails_cleanly(tmp_path, capsys):
    bad = tmp_path / "bad.csv"
    bad.write_text("Part,Quantity\n3001,6\n", encoding="utf-8")
    assert main(["check", str(bad)]) == 1
    assert "could not find a column for colour id" in capsys.readouterr().err


def test_run_is_a_dry_run_unless_buy_is_given():
    args = build_parser().parse_args(["run", SAMPLE])
    assert args.buy is False
    assert args.condition == "new"
    assert args.ships_to == "NL"
    assert args.max_sellers == 3
    assert build_parser().parse_args(["run", SAMPLE, "--buy"]).buy is True


def test_a_command_is_required():
    with pytest.raises(SystemExit):
        build_parser().parse_args([])


class _FakeSession:
    """Stands in for the browser so the argument wiring can be checked."""

    instances = []

    def __init__(self, options):
        self.options = options
        _FakeSession.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return None

    def ensure_login(self, timeout_s):
        return True

    def ship_to_country(self):
        return {"found": True, "country": "Netherlands"}


@pytest.fixture
def captured_run(monkeypatch):
    import bricklink_cart.cli as cli

    _FakeSession.instances.clear()
    captured = {}

    def fake_run_list(session, items, options, state=None, log=print, colors_table=None):
        captured["items"] = items
        captured["options"] = options
        captured["state"] = state
        return []

    monkeypatch.setattr(cli, "BrickLinkSession", _FakeSession)
    monkeypatch.setattr(cli, "run_list", fake_run_list)
    return captured


def test_run_wires_the_flags_into_the_buying_policy(captured_run, tmp_path):
    main(
        [
            "run",
            SAMPLE,
            "--buy",
            "--limit", "2",
            "--max-sellers", "5",
            "--max-unit-price", "0.25",
            "--min-lot-qty", "3",
            "--seller-countries", "NL,BE",
            "--block-store", "Bad Shop",
            "--prefer-store", "Good Shop",
            "--no-partial",
            "--strict-color",
            "--delay", "0",
            "--state", str(tmp_path / "s.json"),
        ]
    )
    options = captured_run["options"]
    policy = options.policy
    assert options.dry_run is False
    assert options.strict_color is True
    assert options.delay_s == 0
    assert policy.condition == "N"
    assert policy.max_sellers_per_item == 5
    assert policy.max_unit_price == 0.25
    assert policy.min_lot_qty == 3
    assert policy.allowed_countries == ("NL", "BE")
    assert policy.blocked_stores == ("Bad Shop",)
    assert policy.preferred_stores == ("Good Shop",)
    assert policy.allow_partial is False
    assert len(captured_run["items"]) == 2


def test_run_defaults_to_a_dry_run_of_new_parts(captured_run):
    main(["run", SAMPLE, "--limit", "1"])
    options = captured_run["options"]
    assert options.dry_run is True
    assert options.policy.condition == "N"
    assert options.policy.consolidate is True
    assert options.verify_color is True
    assert _FakeSession.instances[0].options.headless is False


def test_run_reports_a_ship_to_country_mismatch(captured_run, monkeypatch, capsys):
    monkeypatch.setattr(_FakeSession, "ship_to_country", lambda self: {"found": True, "country": "Germany"})
    main(["run", SAMPLE, "--limit", "1"])
    assert "WARNING BrickLink looks set to ship to 'Germany', not NL" in capsys.readouterr().out


def test_bad_for_sale_options_json_is_rejected(captured_run, capsys):
    assert main(["run", SAMPLE, "--for-sale-options", "{oops"]) == 1
    assert "not valid JSON" in capsys.readouterr().err

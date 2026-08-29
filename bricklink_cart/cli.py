"""``bricklink-cart`` -- read a part list, fill a BrickLink cart.

Sub-commands::

    check    parse the CSV and report on it, without touching the network
    urls     print a filtered BrickLink link per part
    wanted   write a Wanted List XML file you can upload to BrickLink
    colors   show the colour IDs used to cross-check your file
    run      drive the browser (dry run unless you pass --buy)

Nothing here ever checks out, pays, or places an order. ``run --buy`` stops
once the lots are in your cart.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import colors as colormod
from .browser import DEFAULT_PROFILE_DIR, BrickLinkSession, BrowserError, BrowserOptions
from .cart import RunOptions, run_list
from .choose import Policy
from .countries import to_code
from .csvload import CsvError, PartsList, load_csv
from .models import CONDITION_ANY, CONDITION_NEW, CONDITION_USED, STATUS_FAILED, WantedItem
from .report import summary, write_csv
from .state import RunState, default_state_path
from .urls import WANTED_UPLOAD_URL, item_for_sale_url
from .wanted import write_xml

CONDITION_CHOICES = {"new": CONDITION_NEW, "used": CONDITION_USED, "any": CONDITION_ANY}


def _load(args: argparse.Namespace) -> tuple[PartsList, dict[int, str] | None]:
    table = colormod.load_table(args.colors_file) if getattr(args, "colors_file", None) else None
    parts = load_csv(args.csv, colors_table=table)
    return parts, table


def _describe_list(parts: PartsList) -> str:
    lines = [
        f"{parts.source}: {parts.total_lots} part/colour combinations, {parts.total_qty} pieces",
    ]
    match = parts.totals_match()
    if match is True:
        lines.append(f"  the file's own total ({parts.declared_total_qty}) matches what was parsed")
    elif match is False:
        lines.append(
            f"  WARNING the file's total row says {parts.declared_total_qty} pieces, but the rows add up to {parts.total_qty}"
        )
    for warning in parts.warnings:
        lines.append(f"  WARNING {warning}")
    for skipped in parts.skipped:
        lines.append(f"  line {skipped.line} ignored: {skipped.reason}")
    return "\n".join(lines)


def _select(parts: PartsList, args: argparse.Namespace) -> list[WantedItem]:
    items = list(parts.items)
    only = {value.strip() for value in (getattr(args, "only", "") or "").split(",") if value.strip()}
    if only:
        items = [item for item in items if item.item_no in only]
    limit = getattr(args, "limit", 0)
    if limit:
        items = items[:limit]
    return items


# -- commands --------------------------------------------------------------
def cmd_check(args: argparse.Namespace) -> int:
    parts, _ = _load(args)
    print(_describe_list(parts))
    if args.verbose:
        print()
        for item in parts.items:
            print(f"  {item.label()}")
    return 0


def cmd_urls(args: argparse.Namespace) -> int:
    parts, _ = _load(args)
    condition = CONDITION_CHOICES[args.condition]
    for item in _select(parts, args):
        url = item_for_sale_url(item.item_no, item.color_id, item.item_type, condition)
        print(f"{item.qty}\t{item.item_no}\t{item.color_name or item.color_id}\t{url}")
    return 0


def cmd_wanted(args: argparse.Namespace) -> int:
    parts, _ = _load(args)
    items = _select(parts, args)
    target = write_xml(
        args.output,
        items,
        condition=CONDITION_CHOICES[args.condition],
        wanted_list_id=args.list_id,
        notify=False,
    )
    print(f"wrote {target} with {len(items)} entries ({sum(i.qty for i in items)} pieces)")
    print(f"upload it at {WANTED_UPLOAD_URL}")
    return 0


def cmd_colors(args: argparse.Namespace) -> int:
    table = colormod.load_table(args.colors_file) if args.colors_file else colormod.SEED_COLORS
    for color_id in sorted(table):
        print(f"{color_id:>5}  {table[color_id]}")
    print()
    print(colormod.refresh_hint())
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    parts, table = _load(args)
    print(_describe_list(parts))
    items = _select(parts, args)
    if not items:
        print("nothing to do")
        return 1

    policy = Policy(
        condition=CONDITION_CHOICES[args.condition],
        max_sellers_per_item=args.max_sellers,
        max_unit_price=args.max_unit_price,
        min_lot_qty=args.min_lot_qty,
        allowed_countries=tuple(c.strip() for c in (args.seller_countries or "").split(",") if c.strip()),
        blocked_stores=tuple(args.block_store or ()),
        preferred_stores=tuple(args.prefer_store or ()),
        consolidate=not args.no_consolidate,
        allow_partial=not args.no_partial,
    )
    options = RunOptions(
        policy=policy,
        dry_run=not args.buy,
        max_rows=args.max_rows,
        delay_s=args.delay,
        verify_color=not args.no_verify_color,
        strict_color=args.strict_color,
        for_sale_options=json.loads(args.for_sale_options) if args.for_sale_options else None,
        retry_failed=args.retry_failed,
    )
    browser = BrowserOptions(
        profile_dir=Path(args.profile_dir).expanduser(),
        headless=args.headless,
        slow_mo_ms=args.slow_mo,
        timeout_ms=int(args.timeout * 1000),
        executable_path=args.browser_path,
        debug_dir=Path(args.debug_dir).expanduser() if args.debug_dir else None,
    )
    state = RunState.load(
        Path(args.state).expanduser() if args.state else default_state_path(args.csv),
        enabled=not args.no_resume,
    )

    ship_to = to_code(args.ships_to)
    print()
    print(f"  condition   {args.condition}")
    print(f"  ships to    {ship_to}")
    print(f"  sellers     up to {policy.max_sellers_per_item} per part" + (" (no splitting)" if args.no_partial else ""))
    print(f"  mode        {'BUY - lots will be added to your cart' if args.buy else 'dry run'}")
    print()

    results = []
    try:
        with BrickLinkSession(browser) as session:
            if not session.ensure_login(timeout_s=args.login_timeout):
                print("not signed in - giving up", file=sys.stderr)
                return 2
            _warn_ship_to(session, ship_to)
            results = run_list(session, items, options, state=state, log=print, colors_table=table)
    except BrowserError as exc:
        print(f"browser error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\ninterrupted - reporting what was done so far", file=sys.stderr)

    if not results:
        return 2
    print(summary(results, dry_run=options.dry_run))
    if args.report:
        print(f"report written to {write_csv(args.report, results)}")
    if options.dry_run:
        print("\nthis was a dry run. Re-run the same command with --buy to fill the cart.")
    else:
        print("\nCheck your cart before ordering: https://www.bricklink.com/v2/globalcart.page")
    # A part that is simply out of stock is a normal outcome; an error is not.
    return 3 if any(r.status == STATUS_FAILED for r in results) else 0


def _warn_ship_to(session: BrickLinkSession, wanted_code: str) -> None:
    """BrickLink decides who can ship to you from your account setting."""

    try:
        info = session.ship_to_country()
    except Exception:
        info = {}
    found = info.get("country") or ""
    if found and to_code(found) == wanted_code:
        print(f"  BrickLink is set to ship to {found}.")
        return
    if found:
        print(
            f"  WARNING BrickLink looks set to ship to {found!r}, not {wanted_code}. "
            "Change it in Account Settings, or lots from sellers who do not ship to you may be offered."
        )
        return
    print(
        f"  NOTE could not read your BrickLink ship-to country. Make sure it is {wanted_code} "
        "(My BrickLink > Settings > Shipping); the tool also ticks 'ships to me' on each page "
        "and skips lots flagged as not shipping to you."
    )


# -- argument parsing ------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bricklink-cart",
        description="Fill a BrickLink shopping cart from a CSV part list.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "The tool never checks out or pays. 'run' is a dry run unless you pass --buy.\n"
            "Example:\n"
            "  bricklink-cart check parts.csv\n"
            "  bricklink-cart run parts.csv                 # show the plan\n"
            "  bricklink-cart run parts.csv --buy           # fill the cart\n"
        ),
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    def add_common(sub: argparse.ArgumentParser) -> None:
        sub.add_argument("csv", help="part list CSV (BLItemNo, BLColorId, Qty, ...)")
        sub.add_argument("--colors-file", help="JSON {color_id: name} to cross-check colours against")

    def add_selection(sub: argparse.ArgumentParser) -> None:
        sub.add_argument("--only", default="", help="comma separated item numbers to keep")
        sub.add_argument("--limit", type=int, default=0, help="stop after N part/colour combinations")

    check = subparsers.add_parser("check", help="parse and validate the CSV, offline")
    add_common(check)
    check.add_argument("-v", "--verbose", action="store_true", help="list every part")
    check.set_defaults(func=cmd_check)

    urls = subparsers.add_parser("urls", help="print a filtered BrickLink link per part")
    add_common(urls)
    add_selection(urls)
    urls.add_argument("--condition", choices=sorted(CONDITION_CHOICES), default="new")
    urls.set_defaults(func=cmd_urls)

    wanted = subparsers.add_parser("wanted", help="write a BrickLink Wanted List XML")
    add_common(wanted)
    add_selection(wanted)
    wanted.add_argument("-o", "--output", default="wanted-list.xml")
    wanted.add_argument("--condition", choices=sorted(CONDITION_CHOICES), default="new")
    wanted.add_argument("--list-id", default=None, help="existing BrickLink wanted list ID")
    wanted.set_defaults(func=cmd_wanted)

    colors = subparsers.add_parser("colors", help="show known BrickLink colour IDs")
    colors.add_argument("--colors-file", help="JSON {color_id: name} to show instead")
    colors.set_defaults(func=cmd_colors)

    run = subparsers.add_parser("run", help="drive the browser and fill the cart")
    add_common(run)
    add_selection(run)
    run.add_argument("--buy", action="store_true", help="actually click Add to Cart (default is a dry run)")
    run.add_argument("--condition", choices=sorted(CONDITION_CHOICES), default="new")
    run.add_argument("--ships-to", default="NL", help="country the sellers must ship to (default NL)")
    run.add_argument("--seller-countries", default="", help="also restrict where sellers are, e.g. NL,BE,DE")
    run.add_argument("--max-sellers", type=int, default=3, help="how many sellers one part may be split over")
    run.add_argument("--max-unit-price", type=float, default=None, help="skip lots above this price per piece")
    run.add_argument("--min-lot-qty", type=int, default=1, help="ignore lots smaller than this")
    run.add_argument("--block-store", action="append", default=[], help="never buy from this store (repeatable)")
    run.add_argument("--prefer-store", action="append", default=[], help="favour this store (repeatable)")
    run.add_argument("--no-consolidate", action="store_true", help="do not favour stores already in the cart")
    run.add_argument("--no-partial", action="store_true", help="skip a part unless the full quantity is available")
    run.add_argument("--no-verify-color", action="store_true", help="do not check the colour shown on the page")
    run.add_argument("--strict-color", action="store_true", help="skip a part when the page does not state its colour")
    run.add_argument("--max-rows", type=int, default=150, help="how many seller rows to read per part")
    run.add_argument("--delay", type=float, default=2.0, help="seconds between parts (be kind to the site)")
    run.add_argument("--profile-dir", default=str(DEFAULT_PROFILE_DIR), help="browser profile holding your login")
    run.add_argument("--headless", action="store_true", help="no window (only after signing in once)")
    run.add_argument("--browser-path", default=None, help="path to a Chromium binary")
    run.add_argument("--slow-mo", type=int, default=0, help="milliseconds to slow each interaction")
    run.add_argument("--timeout", type=float, default=30.0, help="page timeout in seconds")
    run.add_argument("--login-timeout", type=float, default=300.0, help="seconds to wait for you to sign in")
    run.add_argument("--debug-dir", default=None, help="save HTML and screenshots when something looks wrong")
    run.add_argument("--report", default=None, help="write a per-part CSV report here")
    run.add_argument("--state", default=None, help="resume file (defaults to one per CSV name)")
    run.add_argument("--no-resume", action="store_true", help="ignore what earlier runs added")
    run.add_argument("--retry-failed", action="store_true", help="retry parts an earlier run could not confirm")
    run.add_argument("--for-sale-options", default=None, help='extra JSON options for the BrickLink URL')
    run.set_defaults(func=cmd_run)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except CsvError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except json.JSONDecodeError as exc:
        print(f"error: --for-sale-options is not valid JSON: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

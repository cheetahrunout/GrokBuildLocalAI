# bricklink-cart

Reads a CSV of BrickLink parts and fills your BrickLink shopping cart with
them: **new parts only**, **sellers who ship to the Netherlands**, and the
**colour your file asks for**.

It drives a real browser against your own logged-in BrickLink account. It never
checks out, never pays, never places an order — it stops once the lots are in
the cart, and you review and order yourself.

## Install

```bash
pip install playwright
playwright install chromium
```

Python 3.11 or newer. Nothing else is needed; the rest of the tool is standard
library only.

## Use it

```bash
# 1. Look at the file first. No network, no browser.
python -m bricklink_cart check examples/lego_namen.csv

# 2. See the plan: who would sell you what, and for how much.
python -m bricklink_cart run examples/lego_namen.csv

# 3. Fill the cart.
python -m bricklink_cart run examples/lego_namen.csv --buy --report cart.csv
```

The first `run` opens a browser window and waits for you to sign in to
BrickLink. That login is kept in a profile directory (`~/.bricklink-cart/profile`),
so you only do it once.

`check` on the sample prints:

```
examples/lego_namen.csv: 43 part/colour combinations, 332 pieces
  the file's own total (332) matches what was parsed
```

## The CSV

Your export already works as-is. Required columns, under any of the usual names:

| meaning | accepted headers |
| --- | --- |
| part number | `BLItemNo`, `ItemNo`, `Part`, `PartNo`, `DesignID`, … |
| colour | `BLColorId`, `ColorID`, `Colour`, … |
| quantity | `Qty`, `Quantity`, `Aantal`, `Count`, … |

`PartName`, `ColorName`, `ElementId` and `ItemType` are used when present.
Semicolon files, a UTF-8 BOM, decimal commas, thousands separators, blank rows
and a trailing `Total qty` block are all handled. The same part in two colours
stays two separate lines; the same part *and* colour twice is merged, and the
merge is reported.

## How each requirement is enforced

**New only.** The BrickLink link carries `cond=N`, *and* every scraped row must
say "New" in its own condition cell before it can be bought. A row whose
condition cannot be read is rejected rather than guessed at.

**Ships to the Netherlands.** Three layers, because BrickLink itself decides
this from your account:

1. your account's ship-to country — the tool reads it and warns if it is not NL;
2. BrickLink's own "sellers that ship to me" filter, which the tool ticks on
   every part page;
3. any row flagged "does not ship to your country" is dropped.

Add `--seller-countries NL,BE,DE` if you also want to limit *where the seller
is*, which is a different thing (a German seller usually ships to NL fine).

**The right colour.** The colour ID from your CSV goes into the URL, so
BrickLink filters server-side. On top of that the tool reads the colour the page
is actually showing and compares it: a page showing Red when you asked for Blue
is skipped and reported, never bought. Colour names are matched on whole words,
so `Red` never matches `Reddish Brown` and `Blue` never matches `Dark Bluish
Gray`. Your CSV's own `BLColorId`/`ColorName` pairs are cross-checked before the
browser even opens — that is what catches a wrong colour ID in the file itself.

## Choosing sellers

For each part the cheapest seller who can supply the **whole** quantity wins,
because one lot from one shop beats two parcels. When nobody has enough, the
order is split over at most `--max-sellers` shops (3 by default), preferring
lots big enough to actually finish the job over a cheap handful.

Stores already in this run's cart get a 15% ranking bonus, so the order
collapses onto fewer shops and you pay less shipping. Turn that off with
`--no-consolidate`.

The summary shows the damage per shop:

```
  4 store(s) -- each is a separate order and its own shipping:
    Big Bricks NL                     18 lots   210 pcs  ~EUR6.40
    Steine Haus                        9 lots    64 pcs  ~EUR2.15
```

## Options worth knowing

| flag | what it does |
| --- | --- |
| `--buy` | actually add to the cart; without it you get a dry run |
| `--condition new\|used\|any` | default `new` |
| `--max-sellers N` | how many shops one part may be split over (default 3) |
| `--max-unit-price 0.25` | never pay more than this per piece |
| `--min-lot-qty N` | ignore tiny lots |
| `--seller-countries NL,BE` | restrict where sellers are |
| `--block-store NAME` / `--prefer-store NAME` | repeatable |
| `--no-partial` | skip a part unless the full quantity is available |
| `--only 3001,3002` / `--limit 5` | work on part of the list |
| `--delay 2.0` | seconds between parts; please leave it slow |
| `--report cart.csv` | per-part CSV of what happened |
| `--debug-dir ./debug` | save HTML + screenshots whenever something looks wrong |
| `--headless` | no window (only after you have signed in once) |

Exit code is `0` when the run finished cleanly, `3` if any part errored, `2` if
the browser or login failed.

## Running it twice

Adding to a cart is not repeatable — you would order everything twice. Every
part that was clicked is recorded in `~/.bricklink-cart/state/<name>.json` and
skipped next time:

```
[7/43] 6x Red Brick 2 x 4 (3001, BLColorId 5)
    skipped: already added on 2026-08-29T13:02:11+00:00
```

So you can stop a run with Ctrl-C and start it again later; it picks up where it
stopped. `--retry-failed` re-attempts parts whose add could not be confirmed,
and `--no-resume` ignores the history entirely. If you empty your cart on
BrickLink, delete the state file.

## The Wanted List route

BrickLink's own bulk-buying flow is a wanted list, and it is a good fallback for
anything the cart run could not get:

```bash
python -m bricklink_cart wanted parts.csv -o wanted-list.xml
```

Upload it at <https://www.bricklink.com/v2/wanted/upload.page>, then use
BrickLink's own buying tools against the list. `python -m bricklink_cart urls
parts.csv` prints one ready-made filtered link per part if you would rather
click through by hand.

## If something does not work

BrickLink's HTML has no stable public IDs, so this tool deliberately keys off
the things that cannot change without changing what the page means: the
"Add to Cart" control, the condition cell, the store link, the colour
drop-down. Real page markup was not available when this was written, so if a
run reports `no rows found on the page`:

```bash
python -m bricklink_cart run parts.csv --limit 1 --debug-dir ./debug
```

That saves the page HTML and a screenshot. The row-finding logic is all in
`bricklink_cart/pagejs.py` (`SCRAPE_ROWS`), and the tests in
`tests/test_browser_flow.py` run it against local fixture pages in
`tests/fixtures/`, so it can be adjusted and re-tested without touching the
live site.

Other messages:

- `colour not confirmed on the page` — the page never named a colour. The URL
  filter still applied; add `--strict-color` to skip these instead.
- `could not confirm the lot reached the cart` — the click happened but nothing
  confirmed it. Check your cart; the part is not retried automatically.
- `no lots for sale in this colour` — nobody is selling it new to you today. The
  wanted list route above is the answer.

## Being a good citizen

This drives your own account at human speed. Keep `--delay` at a couple of
seconds, do not run several copies at once, and treat a 43-part list as a
few minutes of work rather than a scrape of the catalogue.

## Tests

```bash
python -m pytest
```

The browser tests run headless Chromium against local fixture pages and skip
themselves if Playwright is not installed. Set `BRICKLINK_CHROMIUM` if your
Chromium lives somewhere unusual.

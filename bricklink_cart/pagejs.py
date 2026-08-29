"""JavaScript injected into the BrickLink page.

BrickLink's markup carries no stable public IDs, so nothing here keys off a
class name. Rows are found by the thing that cannot change without changing
the page's meaning -- the "Add to Cart" control -- and every row we touch is
stamped with a ``data-blcart-*`` attribute so Python can click it back.
"""

from __future__ import annotations

# Finds the lots-for-sale rows, stamps them, and returns their text.
SCRAPE_ROWS = r"""
(options) => {
  const maxRows = (options && options.maxRows) || 200;
  const CART_TEXT = /add\s*to\s*cart/i;
  const CART_ATTR = /addtocart|add_to_cart|addcart/i;
  const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();

  const isCartControl = (el) => {
    if (!el || !el.getAttribute) return false;
    if (el.disabled) return false;
    const text = [el.innerText, el.value, el.title, el.getAttribute('aria-label'), el.getAttribute('alt')];
    if (text.some((t) => typeof t === 'string' && CART_TEXT.test(t))) return true;
    const attrs = [el.id, el.className, el.getAttribute('onclick'), el.getAttribute('href'), el.name];
    return attrs.some((a) => typeof a === 'string' && CART_ATTR.test(a));
  };

  const controls = Array.from(
    document.querySelectorAll('a, button, input[type=button], input[type=submit], input[type=image]')
  ).filter(isCartControl);

  let strategy = 'cart-control';
  const rows = [];
  const seen = new Set();
  for (const control of controls) {
    const row = control.closest('tr') || control.closest('[class*=row], [class*=lot]');
    if (!row || seen.has(row)) continue;
    seen.add(row);
    rows.push(row);
  }

  if (rows.length === 0) {
    strategy = 'none';
    for (const table of Array.from(document.querySelectorAll('table'))) {
      const head = clean(table.innerText).slice(0, 400).toLowerCase();
      if (head.includes('qty') && (head.includes('price') || head.includes('each'))) {
        const body = Array.from(table.querySelectorAll('tr')).filter((r) => r.querySelectorAll('td').length >= 2);
        if (body.length) {
          rows.push(...body);
          strategy = 'table-header';
        }
        break;
      }
    }
  }

  const out = [];
  rows.slice(0, maxRows).forEach((row, index) => {
    row.setAttribute('data-blcart-row', String(index));
    const cellEls = Array.from(row.querySelectorAll('td, th'));
    const cells = (cellEls.length ? cellEls : [row]).map((c) => clean(c.innerText));
    const links = Array.from(row.querySelectorAll('a')).map((a) => [clean(a.innerText), a.href || '']);
    const hints = Array.from(row.querySelectorAll('img, [title]'))
      .map((e) => clean(e.getAttribute('alt') || e.getAttribute('title') || ''))
      .filter(Boolean);
    const cart = Array.from(row.querySelectorAll('a, button, input')).find(isCartControl) || null;
    const qty = Array.from(row.querySelectorAll('input')).find((inp) => {
      const type = (inp.type || 'text').toLowerCase();
      return (type === 'text' || type === 'number') && !inp.readOnly && !inp.disabled && !isCartControl(inp);
    });
    if (cart) cart.setAttribute('data-blcart-add', String(index));
    if (qty) qty.setAttribute('data-blcart-qty', String(index));
    out.push({ index, cells, links, hints, hasCart: !!cart, hasQty: !!qty });
  });

  const body = clean(document.body ? document.body.innerText : '');
  return {
    strategy,
    rows: out,
    truncated: rows.length > maxRows,
    empty: /no (items|lots)[^.]{0,20}(for sale|available)|there are no items/i.test(body),
    signedOut: /(sign in|log in) to (see|view|buy)/i.test(body),
  };
}
"""

# Everything on the page that claims to say which colour we are looking at.
READ_COLOR_CONTEXT = r"""
() => {
  const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const selects = Array.from(document.querySelectorAll('select')).slice(0, 40).map((s) => {
    const opt = s.selectedOptions && s.selectedOptions[0];
    return { name: clean(s.name || s.id || ''), text: clean(opt ? opt.textContent : '') };
  });
  const tagged = Array.from(document.querySelectorAll('[id*=olor], [class*=olor]'))
    .slice(0, 40)
    // An element wrapping a <select> shows every option at once, which names
    // half the colour chart; only the selected option above means anything.
    .filter((e) => !e.querySelector('select, option'))
    .map((e) => clean(e.innerText))
    .filter((t) => t && t.length < 120);
  const heading = clean((document.querySelector('h1, h2, #item-name-title') || {}).innerText || '');
  return { selects, tagged, heading, title: clean(document.title) };
}
"""

# The number badge on the cart link, used to confirm an add really landed.
READ_CART_COUNT = r"""
() => {
  const num = (s) => {
    const m = (s || '').replace(/\s+/g, ' ').match(/\d[\d,.]*/);
    return m ? parseInt(m[0].replace(/[,.]/g, ''), 10) : null;
  };
  for (const sel of ['[id*=cartcount i]', '[class*=cart-count i]', '[class*=cartcount i]', '[id*=cartitemcount i]']) {
    const el = document.querySelector(sel);
    if (el) {
      const n = num(el.innerText || el.textContent);
      if (n !== null) return n;
    }
  }
  for (const a of Array.from(document.querySelectorAll('a[href*=globalcart], a[href*=cart]'))) {
    const n = num(a.innerText);
    if (n !== null) return n;
  }
  return null;
}
"""

# Is this browser profile signed in?
READ_LOGIN_STATE = r"""
() => {
  const has = (sel) => !!document.querySelector(sel);
  const body = (document.body ? document.body.innerText : '').slice(0, 4000);
  const loggedIn = has('a[href*=logout]') || has('a[href*=myBLAccount]') || /my account/i.test(body);
  const loggedOut = /\b(log ?in|sign ?in)\b/i.test(body) && has('a[href*=login]');
  return { loggedIn, loggedOut, url: location.href };
}
"""

# A confirmation pop-up, if BrickLink shows one after clicking Add to Cart.
FIND_CONFIRM_DIALOG = r"""
() => {
  const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const CONFIRM = /\b(add to cart|confirm|continue|submit|ok)\b/i;
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  const boxes = Array.from(
    document.querySelectorAll('[role=dialog], dialog, .modal, [class*=modal], [class*=dialog], [class*=popup], [class*=lightbox]')
  ).filter(visible);
  for (const box of boxes) {
    const buttons = Array.from(box.querySelectorAll('button, a, input[type=button], input[type=submit]')).filter(visible);
    const button =
      buttons.find((b) => /add to cart/i.test(clean(b.innerText || b.value || b.title || ''))) ||
      buttons.find((b) => CONFIRM.test(clean(b.innerText || b.value || b.title || '')));
    if (!button) continue;
    const qty = Array.from(box.querySelectorAll('input')).find((i) => {
      const type = (i.type || 'text').toLowerCase();
      return (type === 'text' || type === 'number') && visible(i) && !i.readOnly && !i.disabled;
    });
    button.setAttribute('data-blcart-confirm', '1');
    if (qty) qty.setAttribute('data-blcart-confirm-qty', '1');
    return { found: true, hasQty: !!qty, text: clean(box.innerText).slice(0, 300) };
  }
  return { found: false, hasQty: false, text: '' };
}
"""

# Did the page say the lot landed in the cart?
READ_ADD_FEEDBACK = r"""
() => {
  const body = (document.body ? document.body.innerText : '').replace(/\s+/g, ' ');
  const ok = /(added to (your )?cart|item[s]? added|has been added|in your cart)/i.test(body);
  const err = body.match(/(only \d+ available|not enough|exceeds|minimum buy|does not ship|cannot be added|error)/i);
  return { ok, error: err ? err[0] : '' };
}
"""

# Tick BrickLink's own "sellers that ship to me" filter, whatever it is called.
ENSURE_SHIPS_TO_FILTER = r"""
() => {
  const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const WANT = /ship(s|ping)?\s+to\s+(me|my country|you|your country)/i;
  for (const box of Array.from(document.querySelectorAll('input[type=checkbox]'))) {
    const label =
      (box.id && document.querySelector(`label[for="${box.id}"]`)) ||
      box.closest('label') ||
      box.parentElement;
    const text = clean(label ? label.innerText : '') || clean(box.title || box.name || '');
    if (!WANT.test(text)) continue;
    if (box.checked) return { found: true, changed: false, label: text.slice(0, 120) };
    box.click();
    return { found: true, changed: true, label: text.slice(0, 120) };
  }
  return { found: false, changed: false, label: '' };
}
"""

# Best effort read of the account's "ship to" country.
READ_SHIP_TO_COUNTRY = r"""
() => {
  const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const WANT = /ship(ping)?\s*(to|country)|deliver to|your country/i;
  for (const select of Array.from(document.querySelectorAll('select'))) {
    const label = clean(select.name || select.id || '');
    const near = clean((select.closest('label, div, td, li') || {}).innerText || '');
    if (!WANT.test(label) && !WANT.test(near)) continue;
    const opt = select.selectedOptions && select.selectedOptions[0];
    if (opt) return { found: true, country: clean(opt.textContent), where: 'select' };
  }
  const nodes = Array.from(document.querySelectorAll('a, span, div, li')).slice(0, 4000);
  for (const node of nodes) {
    const text = clean(node.innerText);
    if (text.length > 60 || !WANT.test(text)) continue;
    const match = text.match(/(?:to|country)[:\s]+([A-Za-z .]{3,40})$/i);
    if (match) return { found: true, country: clean(match[1]), where: 'text' };
  }
  return { found: false, country: '', where: '' };
}
"""

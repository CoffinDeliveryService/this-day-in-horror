#!/usr/bin/env python3
"""Render a local preview of the real plugin templates.

Reads the actual src/*.liquid files and data/days.json, so the preview always
reflects what is deployed — it cannot drift from the templates the way a
hand-copied preview would.

Usage:
    python3 scripts/preview.py                    # today, full layout
    python3 scripts/preview.py 10-31              # a specific day
    python3 scripts/preview.py 10-31 quadrant     # a specific layout
    python3 scripts/preview.py --all              # every layout, today
    python3 scripts/preview.py --devices          # FULL on OG, TRMNL X, X portrait

Writes preview/preview.html — open it in a browser.

Note: this implements only the small subset of Liquid these templates use
(assign, if/else, dotted and bracket lookups, and the date/plus/upcase/
truncate filters). It is a preview aid, not a general Liquid engine; TRMNL
itself renders with real Liquid.
"""
import argparse
import json
import html
import re
import sys
import time
import calendar
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSS_URL = "https://trmnl.com/css/latest/plugins.css"
FONT_BASE = "https://trmnl.com"
JS_URL = "https://trmnl.com/js/latest/plugins.js"
CSS_MAX_AGE = 7 * 24 * 3600  # re-download the cached framework CSS weekly

# Device/orientation matrix. TRMNL gates responsive classes on screen classes:
# `lg:` needs .screen--lg, portrait variants need .screen--portrait, and the
# cqw/cqh units resolve against .layout (container-type: size).
DEVICES = {
    "og":         {"label": "OG 800x480",            "w": 800,  "h": 480,  "cls": "screen--og screen--sm screen--1bit"},
    "x_landscape":{"label": "TRMNL X 1040x780",      "w": 1040, "h": 780,  "cls": "screen--v2 screen--lg"},
    "x_portrait": {"label": "TRMNL X portrait 780x1040", "w": 780, "h": 1040, "cls": "screen--v2 screen--lg screen--portrait"},
    # Real-world BYOD device: Kindle Paperwhite 7th gen reports screen--md, and
    # owners can set a text scale that inflates every font.
    "kindle_md": {"label": "Kindle PW7 905x670 (md)", "w": 905, "h": 670,
                  "cls": "screen--amazon_kindle_paperwhite_7th_gen screen--md"},
    "kindle_md_xl": {"label": "Kindle PW7 (md, text xlarge)", "w": 905, "h": 670,
                     "cls": "screen--amazon_kindle_paperwhite_7th_gen screen--md screen--text-scale-xlarge"},
    "kindle_md_xl_port": {"label": "Kindle PW7 portrait (md, xlarge)", "w": 670, "h": 905,
                          "cls": "screen--amazon_kindle_paperwhite_7th_gen screen--md screen--portrait screen--text-scale-xlarge"},
}

# TRMNL screen sizes, in pixels
SIZES = {
    "full": (800, 480),
    "half_horizontal": (800, 240),
    "half_vertical": (400, 480),
    "quadrant": (400, 240),
}

# Seconds to add to UTC when previewing (TRMNL supplies trmnl.user.utc_offset).
UTC_OFFSET = -7 * 3600


# --------------------------------------------------------------------------
# A deliberately small Liquid subset
# --------------------------------------------------------------------------

def resolve(expr, ctx):
    """Resolve a literal or a variable path like days[mmdd] or entry.title."""
    expr = expr.strip()
    if not expr:
        return ""
    if (expr[0] == expr[-1] == '"') or (expr[0] == expr[-1] == "'"):
        return expr[1:-1]
    if re.fullmatch(r"-?\d+", expr):
        return int(expr)

    # split on dots and [...] segments
    parts = re.findall(r"[^.\[\]]+|\[[^\]]+\]", expr)
    val = ctx
    for p in parts:
        if p.startswith("["):
            key = resolve(p[1:-1], ctx)
        else:
            key = p
        if isinstance(val, dict):
            val = val.get(key if isinstance(key, str) else str(key))
        else:
            val = getattr(val, str(key), None)
        if val is None:
            return None
    return val


def apply_filter(val, name, arg, ctx):
    if name == "date":
        fmt = resolve(arg, ctx)
        if val == "now":
            val = int(time.time())
        if fmt == "%s":
            return str(int(val))
        return time.strftime(fmt, time.gmtime(int(val)))
    if name == "plus":
        return int(val) + int(resolve(arg, ctx) or 0)
    if name == "minus":
        return int(val) - int(resolve(arg, ctx) or 0)
    if name == "escape":
        return html.escape(str(val or ""), quote=True)
    if name == "upcase":
        return str(val).upper()
    if name == "downcase":
        return str(val).lower()
    if name == "truncate":
        n = int(resolve(arg, ctx))
        s = str(val)
        return s if len(s) <= n else s[: max(n - 3, 0)] + "..."
    raise ValueError(f"preview.py does not implement the '{name}' filter")


def evaluate(expr, ctx):
    """Evaluate 'value | filter: arg | filter2'."""
    # split on | that are not inside quotes
    parts = re.split(r"\|(?=(?:[^\"']*[\"'][^\"']*[\"'])*[^\"']*$)", expr)
    val = resolve(parts[0], ctx)
    for f in parts[1:]:
        f = f.strip()
        if ":" in f:
            name, arg = f.split(":", 1)
        else:
            name, arg = f, ""
        val = apply_filter(val, name.strip(), arg.strip(), ctx)
    return val



def evaluate_condition(expr, ctx):
    """Support `a == b`, `a != b`, and plain truthiness."""
    for op in ("==", "!="):
        if op in expr:
            left, right = expr.split(op, 1)
            lv = evaluate(left.strip(), ctx)
            if right.strip() == "blank":
                equal = lv is None or (isinstance(lv, str) and not lv.strip())
            else:
                equal = lv == evaluate(right.strip(), ctx)
            return equal if op == "==" else not equal
    return evaluate(expr, ctx)

def render(tpl, ctx):
    """Render assigns, if/else blocks, and {{ }} output."""
    tpl = re.sub(r"\{%-?\s*comment\s*-?%\}.*?\{%-?\s*endcomment\s*-?%\}", "", tpl, flags=re.S)
    # {% assign x = ... %}
    def do_assign(m):
        ctx[m.group(1)] = evaluate(m.group(2), ctx)
        return ""

    # Process assigns and conditionals in document order.
    out, pos = [], 0
    tag = re.compile(r"\{%-?\s*(assign|if|else|endif)\b(.*?)-?%\}", re.S)
    while True:
        m = tag.search(tpl, pos)
        if not m:
            out.append(tpl[pos:])
            break
        out.append(tpl[pos : m.start()])
        kind, body = m.group(1), m.group(2).strip()

        if kind == "assign":
            name, expr = body.split("=", 1)
            ctx[name.strip()] = evaluate(expr, ctx)
            pos = m.end()

        elif kind == "if":
            # find matching else/endif at the same nesting depth
            depth, i = 1, m.end()
            else_at = None
            while depth:
                m2 = tag.search(tpl, i)
                if not m2:
                    raise ValueError("unclosed {% if %}")
                k = m2.group(1)
                if k == "if":
                    depth += 1
                elif k == "else" and depth == 1:
                    else_at = (m2.start(), m2.end())
                elif k == "endif":
                    depth -= 1
                    if depth == 0:
                        end_at = (m2.start(), m2.end())
                i = m2.end()

            if else_at:
                truthy = tpl[m.end() : else_at[0]]
                falsy = tpl[else_at[1] : end_at[0]]
            else:
                truthy, falsy = tpl[m.end() : end_at[0]], ""

            val = evaluate_condition(body, ctx)
            chosen = truthy if val not in (None, False, "") else falsy
            out.append(render(chosen, ctx))
            pos = end_at[1]

        else:  # stray else/endif (already consumed by the if branch)
            pos = m.end()

    text = "".join(out)
    return re.sub(r"\{\{-?\s*(.*?)\s*-?\}\}",
                  lambda m: str(evaluate(m.group(1), ctx) or ""), text)


# --------------------------------------------------------------------------

def framework_css(out_dir, version="latest"):
    """Cache plugins.css next to the preview.

    Browsers refuse to apply a remote stylesheet to a file:// page in some
    sandboxes, which silently produces an unstyled — and therefore misleading
    — preview. Referencing a local copy avoids that.
    """
    css = out_dir / "plugins.css"
    fresh = css.exists() and (time.time() - css.stat().st_mtime) < CSS_MAX_AGE
    if not fresh:
        try:
            req = urllib.request.Request(CSS_URL.replace("/latest/", f"/{version}/"), headers={"User-Agent": "ThisDayInHorror/1.0"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                css.write_bytes(resp.read())
            print(f"  cached framework CSS ({css.stat().st_size // 1024} KB)")
        except Exception as e:
            if not css.exists():
                print(f"  WARNING: could not fetch framework CSS ({e});")
                print("           preview will be unstyled and NOT representative.")
                return CSS_URL.replace("/latest/", f"/{version}/")
            print(f"  note: using cached framework CSS (refresh failed: {e})")
    cache_fonts(out_dir, css.read_text(errors="replace"))
    return localize_css(out_dir)



def localize_css(out_dir):
    """Keep the upstream stylesheet intact; rewrite font URLs for file previews."""
    css = (out_dir / "plugins.css").read_text()
    localized = re.sub(r'url\((["\']?)/fonts/', r'url(\1fonts/', css)
    target = out_dir / "plugins.local.css"
    if not target.exists() or target.read_text() != localized:
        target.write_text(localized)
    return target.name


def font_names(css_text):
    return sorted(set(re.findall(r'url\(\s*["\']?/fonts/([^"\')]+)', css_text)))


def cache_fonts(out_dir, css_text):
    """The framework CSS references /fonts/*; mirror them so text measures correctly.

    Without the real Inter, the browser silently substitutes a fallback that is
    ~8% narrower, which makes every width/line-count check optimistic.
    """
    import urllib.request
    names = font_names(css_text)
    fonts = out_dir / "fonts"
    fonts.mkdir(exist_ok=True)
    for n in names:
        dest = fonts / n
        if dest.exists() and dest.stat().st_size:
            continue
        try:
            req = urllib.request.Request(FONT_BASE + "/fonts/" + n,
                                         headers={"User-Agent": "Mozilla/5.0"})
            dest.write_bytes(urllib.request.urlopen(req, timeout=60).read())
        except Exception as exc:
            print(f"  warning: could not cache font {n}: {exc}")

def framework_js(out_dir, version="latest"):
    """Cache plugins.js — it implements the data-clamp / clamp--N line clamping,
    so without it the preview would not reflect how text is trimmed."""
    js = out_dir / "plugins.js"
    fresh = js.exists() and (time.time() - js.stat().st_mtime) < CSS_MAX_AGE
    if not fresh:
        try:
            req = urllib.request.Request(JS_URL.replace("/latest/", f"/{version}/"), headers={"User-Agent": "ThisDayInHorror/1.0"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                js.write_bytes(resp.read())
            print(f"  cached framework JS ({js.stat().st_size // 1024} KB)")
        except Exception as e:
            if not js.exists():
                print(f"  WARNING: could not fetch framework JS ({e}); clamping will not run.")
                return JS_URL.replace("/latest/", f"/{version}/")
    return js.name


def build_context(mmdd, days):
    fixed = calendar.timegm(time.strptime(f"2024-{mmdd}", "%Y-%m-%d")) - UTC_OFFSET
    return {
        "days": days,
        "trmnl": {"user": {"utc_offset": UTC_OFFSET}},
        # make "now" resolve to the requested day so any date can be previewed
        "now": fixed,
        "__now__": fixed,
    }


def render_layout(layout, mmdd, days):
    tpl = (ROOT / "src" / f"{layout}.liquid").read_text()
    ctx = build_context(mmdd, days)
    # the templates start from the literal "now"; point it at the chosen day
    tpl = tpl.replace('"now" | date: "%s"', '__now__ | date: "%s"', 1)
    return render(tpl, ctx)


def prepare_framework(out_dir, version="latest", offline=False):
    if version != "latest" and not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Framework version must be latest or X.Y.Z")
    cache = out_dir if version == "latest" else out_dir / "framework" / version
    cache.mkdir(parents=True, exist_ok=True)
    if offline:
        if not all((cache / name).is_file() for name in ("plugins.css", "plugins.js")):
            raise ValueError(f"Offline preview requires cached CSS and JS for {version}")
        css_href, js_href = localize_css(cache), "plugins.js"
    else:
        css_href = framework_css(cache, version)
        js_href = framework_js(cache, version)
    prefix = cache.relative_to(out_dir)
    def href(name):
        return name if name.startswith("https://") else (prefix / name).as_posix()
    return href(css_href), href(js_href)


def gallery_html(mmdd, days, layouts, devices, css_href, js_href):
    blocks = []
    if devices:
        for dev in devices:
            d = DEVICES[dev]
            for layout in layouts:
                # Slot geometry within the device screen
                w, h = d["w"], d["h"]
                if layout == "half_horizontal": h = h // 2
                elif layout == "half_vertical": w = w // 2
                elif layout == "quadrant":      w, h = w // 2, h // 2
                blocks.append(f"""
  <figure data-device="{dev}" data-layout="{layout}">
    <figcaption>{d['label']} &middot; {layout}</figcaption>
    <div class="screen {d['cls']}" style="width:{w}px;height:{h}px">
      <div class="view view--{layout}">{render_layout(layout, mmdd, days)}</div>
    </div>
  </figure>""")
    else:
        for layout in layouts:
            if layout not in SIZES:
                sys.exit(f"unknown layout {layout!r}; choose from {', '.join(SIZES)}")
            w, h = SIZES[layout]
            blocks.append(f"""
  <figure data-device="og" data-layout="{layout}">
    <figcaption>{layout} &middot; {w}&times;{h}</figcaption>
    <div class="screen screen--og screen--sm screen--1bit" style="width:{w}px;height:{h}px">
      <div class="view view--{layout}">{render_layout(layout, mmdd, days)}</div>
    </div>
  </figure>""")

    html = f"""<!doctype html>
<html><head>
<meta charset="utf-8">
<title>This Day in Horror — {mmdd}</title>
<link rel="stylesheet" href="{css_href}">
<script src="{js_href}"></script>
<style>
  body {{ background:#e5e5e5; margin:0; }}
  .gallery {{ font-family:system-ui,sans-serif; padding:32px;
              display:flex; flex-wrap:wrap; gap:32px; align-items:flex-start; }}
  .gallery figure {{ margin:0; }}
  .gallery figcaption {{ font-size:12px; color:#444; margin-bottom:6px;
                         font-family:ui-monospace,monospace; }}
  .gallery .screen {{ background:#fff; outline:10px solid #222; overflow:hidden; }}
</style>
</head><body>
<!-- The framework scopes every rule under .trmnl, so the wrapper is required. -->
<div class="trmnl gallery">{''.join(blocks)}
</div>
</body></html>"""

    return html


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("date", nargs="?", default=time.strftime("%m-%d"))
    parser.add_argument("layout", nargs="?", default="full", choices=SIZES)
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--devices", action="store_true")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--framework-version", default="latest", help="Use a pinned TRMNL release, e.g. 3.2.0")
    args = parser.parse_args()
    days = json.loads((ROOT / "data" / "days.json").read_text())["days"]
    if args.date not in days:
        parser.error(f"no entry for {args.date}")
    out_dir = ROOT / "preview"
    try:
        css_href, js_href = prepare_framework(out_dir, args.framework_version, args.offline)
    except ValueError as exc:
        parser.error(str(exc))
    layouts = list(SIZES) if args.all else [args.layout]
    devices = list(DEVICES) if args.devices else None
    out = out_dir / "preview.html"
    out.write_text(gallery_html(args.date, days, layouts, devices, css_href, js_href))
    entry = days[args.date]
    print(f"wrote {out}")
    print(f"  {args.date}: {entry['title']} ({entry['year']}) - {', '.join(layouts)}")


if __name__ == "__main__":
    main()

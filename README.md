# This Day in Horror

A TRMNL plugin that shows one piece of horror history for the current date — a
film released that day, or a birth or death in the genre — with an image, the
year, and the title, dithered for e-ink.

**[Install it from the TRMNL recipe directory](https://usetrmnl.com/recipes/444021)** — one click, nothing to set up.

## Install

The easiest route is the published recipe:
**[usetrmnl.com/recipes/444021](https://usetrmnl.com/recipes/444021)** → Install.
Nothing to host, no account to connect, no maintenance. The full year ships
inside the plugin.

To set it up by hand instead — or to run a modified copy:

1. On usetrmnl.com go to **Plugins → Private Plugin → Add New** and name it
   `This Day in Horror`.
2. Set **Strategy** to **Static**. Leave the polling URL empty.
3. Paste the contents of [`data/static_data.json`](data/static_data.json) into
   the *Static data* field.
4. Open **Edit Markup** and paste each file from [`src/`](src/) into the matching
   tab: `full.liquid`, `half_horizontal.liquid`, `half_vertical.liquid`,
   `quadrant.liquid`.
5. Save, then add the plugin to a playlist.

Set the refresh rate to anything you like. The day rolls over within one refresh
interval of your local midnight. The date comes from your TRMNL account timezone
via `trmnl.user.utc_offset`.

**Strategy must be Static.** TRMNL skips regenerating a screen when a polled
response is unchanged (`Skipping: No change in data` in the device logs). Because
the dataset never changes, a polled version of this plugin would freeze on
whichever day it first rendered. Static data is
[exempt from that skip](https://help.trmnl.com/en/articles/10113695-how-refresh-rates-work)
and re-renders every time.

That's the whole install. Everything below is only for changing what a day shows.

---

## Changing a day

Add or replace an entry in [`data/curated.json`](data/curated.json), keyed by
`MM-DD`:

```json
"10-25": {
  "year": 1978,
  "category": "release",
  "title": "Halloween",
  "wiki": "Halloween (1978 film)",
  "fact": "John Carpenter's Halloween premiered in Kansas City in 1978, shot in just twenty days."
}
```

`title` and `year` are what appear on screen. `wiki` is the English Wikipedia
article title the image is pulled from. `category` is the small header label —
one of `release`, `premiere`, `death`, `birth`, `publication`, `trivia`. `fact` is kept for
reference and is not currently rendered on any layout. Add `date_source` (a primary or reliable source URL) for researched entries; `region` can identify a verified regional release such as `DE`; the screen always shows the plain `RELEASE` label. Film releases and premieres should show the original movie poster, not a cast/director portrait or still. Use portraits for births/deaths and relevant covers for publications. Record artwork source, kind and reuse status in the rich dataset; non-free images need a separate rights review before publication.

To reject a film the generator picked without writing a replacement, add its
Wikipedia title to `BLOCKLIST` in [`scripts/build.py`](scripts/build.py). The
next most notable film for that date takes its place.

Then rebuild and review the new `static_data.json` before pasting it into the plugin:

```bash
python3 scripts/build.py
```

The default build preserves existing automatic entries and images, fetching only
when a new selection or image is required. Use `--refresh-candidates` to
explicitly reconsider automatic selections. Use `--offline` to rebuild without
network access; it fails if a change needs new external data.

## How the 366 days are assembled

`build.py` produces one entry for every date, from two sources:

| Source | Days | How |
| --- | --- | --- |
| `data/curated.json` | 84 | Written by hand — the dates worth getting right |
| Wikidata | 282 | Every remaining date, filled automatically |

Curated entries win when both sources have something for the same date.

For the automatic entries, `build.py` queries Wikidata for horror films with an exact
release date, ranks the candidates for each date by how many Wikipedia language
editions they appear in, keeps the most notable one, and pulls its lead image
from Wikipedia. The build tags new artwork `portrait`, `landscape` or
`square` from the real image dimensions (currently 348 / 14 / 4); the templates
size images differently per tag.

Output:

| File | Purpose |
| --- | --- |
| `data/static_data.json` | The file you paste into TRMNL |
| `data/days.json` | Same data, read by the local preview |
| `data/days.full.json` | Unminified, keeps `wiki`/`source`/`fact` for editing |

TRMNL rejects payloads over **100 KB**. `static_data.json` is currently ~67 KB;
the build rejects payloads above the limit before writing files. Editorial facts stay in the rich dataset, and the production payload preserves long-title flags.

## Local preview

```bash
python3 scripts/preview.py                 # today, full view
python3 scripts/preview.py 10-31 --all     # every view, Halloween
python3 scripts/preview.py 12-03 --devices # every device and orientation
python3 scripts/preview.py 10-26 --all --devices --offline # use cached framework
python3 scripts/preview.py 10-26 --all --devices --framework-version 3.2.0 # match live version
```

Open `preview/preview.html` in a browser.

It renders the actual `src/*.liquid` files against the actual data, so it can't
drift from what's deployed. First run caches TRMNL's framework CSS and JS into
`preview/` (~17 MB, git-ignored) and rewrites the cached font URLs to load locally. It wraps output in `.trmnl`, which the
framework requires — without that class every rule is unscoped and the page
renders unstyled.

Two limits: it implements only the Liquid these templates use (`assign`,
`if`/`else` with `==`, dotted and bracket lookups, and the `date`, `plus`,
`upcase`, `truncate` filters), and it models screen size and text scale but not a
device's `scale_factor` or `ui_scale`. On BYOD hardware it under-predicts
rendered text size — check the PNG your device downloads from the dashboard
instead.

## Validation and maintenance

```bash
python3 scripts/build.py --check
python3 -m unittest discover -s tests -v
python3 scripts/audit.py
python3 scripts/audit.py --check-images --date 10-26
python3 scripts/audit.py --export preview/editorial-review.csv
```

The tests cover all date/layout combinations, midnight rollover, long-title flags,
missing artwork, reproducibility and payload limits. CI runs them on every push
and pull request. The optional image audit checks public URLs without altering
the calendar. A successful availability check does not establish image rights. The review CSV
lists every date, source, date verification status, repeat subjects, artwork
kind, source file page, poster-filename candidates and image-rights review status. The filename heuristic is only a review queue, not proof of visual content or reuse permission. For manually added film posters, use the
original theatrical poster; avoid non-free reuse unless the rights basis is
confirmed. The August 14 Monster Squad poster is sourced from [Wikipedia](https://en.wikipedia.org/wiki/File:Monstersquadposter.jpg), whose fair-use rationale applies to Wikipedia; it is not a license for this recipe.

Browser layout QA uses the live recipe's pinned framework release 3.2.0 and
synthetic test images of each orientation (not actual posters). It checks
representative long titles, all categories, leap day, missing art and missing
dates across 24 device/layout combinations, with screenshots and a JSON report.
The CI job now blocks on reported overflow after the representative matrix passed with zero flags. To run it locally:

```bash
python3 -m pip install playwright==1.56.0
python3 -m playwright install chromium
python3 scripts/visual_qa.py --framework-version 3.2.0
```

Use `--strict` to enforce the reviewed geometry baseline. Inspect real device previews and
existing poster rights separately; fixture-based geometry is not hardware QA.

### Deployment checklist

1. Validate the static payload and compare the proposed dates against the current recipe.
2. Review browser QA reports and all four layout previews on a private test copy. Check Kindle PW7 text scale and midnight rollover.
3. Review source/rights for changed artwork and save a backup of live markup and static JSON.
4. With Mike's approval, paste the new JSON and all four templates together, retain Static strategy and OAuth disabled, then save and refresh.
5. Check the device timeline for successful render and delivery. Restore the backed-up JSON and templates if anything regresses.

The Static strategy needs no OAuth or API credentials. If an older plugin configuration
retains credentials, confirm the provider and revoke unused credentials at the
provider; do not put secrets in the repository.

## Editing the layouts

- **Images are sized by orientation.** Portrait art is driven from height with the
  width capped; landscape art is driven from width with the height capped and
  stacks above the text to use the full column. `image--contain` letterboxes the
  remainder, so any aspect ratio is safe.
- **Use container units, not fixed pixels.** `w--[60cqw]` scales with the slot;
  `w--40` is 160px on every device.
- **Keep `flex-none` on the image.** Without it the text column shrinks the image
  and the specified width silently doesn't apply.
- **`lg:` only applies on TRMNL X.** It's gated on a `.screen--lg` class. BYOD
  devices reporting `screen--md` fall through to the base classes, so the base
  classes must scale too.

## Caveats

Automatic entries use each film's earliest exact release date on Wikidata, which
is sometimes a festival premiere rather than the wide release. Override any date
in `curated.json`.

Images are hot-linked from Wikipedia and Wikimedia at low resolution. Most are
posters; some are stills or portraits, which is why entries carry an orientation
tag.

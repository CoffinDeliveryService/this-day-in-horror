# This Day in Horror

## Product and deployment

- Preserve the Static strategy, local-date lookup via `trmnl.user.utc_offset`, and 15-minute recommended refresh interval. The plugin has no backend and needs no OAuth, credentials or polling URL.
- Preserve all 366 dates, including leap day. Hand-curated entries win. Existing generated selections stay in place unless explicitly reviewed or a curated override/blocklist requires replacement.
- Edit `data/curated.json` for editorial changes. `data/days.full.json` is the rich working snapshot. Use the shared serializer to generate `days.json` and `static_data.json`; never manually patch just one generated file. Keep static payload at or below 100,000 bytes. Facts and editorial metadata stay in the rich copy.
- Keep third-party credentials, local caches, personal support correspondence and absolute local paths out of Git. Do not deploy to the live recipe without Mike's approval.

## Design

- For film releases and premieres, always prefer the original theatrical movie poster for that specific film and year, not director portraits, cast photos, stills, or remakes. Use relevant portraits for births/deaths and book covers or illustrations for publications. Record an explicit exception only after review.
- Keep on-screen release labels as RELEASE; retain verified regional information in the data only.
- Artwork is the primary visual. Preserve portrait/landscape/square sizing, container-relative units and full titles without automatic ellipses.
- Maintain all four layouts, original TRMNL, TRMNL X landscape and portrait, and BYOD larger text-scale support. Use the actual TRMNL framework; preview locally before reviewing on hardware.
- The local preview is a limited Liquid interpreter, not the production renderer. Compare with TRMNL dashboard/device exports before publication. Check long titles, varied artwork, leap day, midnight rollover and missing artwork.
- Review the source and license of images before adding replacements. Existing URLs are Wikimedia lead images; being hosted there does not establish reuse rights.

## Commands

- `python3 scripts/build.py --offline` regenerates from the existing calendar snapshot without fetching external data.
- `python3 scripts/build.py --check` validates the committed dataset and production copies.
- `python3 -m unittest discover -s tests -v` runs the regression suite.
- `python3 scripts/preview.py 10-26 --all --devices --offline` builds the local device matrix with cached framework files. Omit `--offline` when initially downloading the framework.
- `python3 scripts/visual_qa.py --framework-version 3.2.0` runs the browser geometry test matrix (requires Playwright/Chromium). Match the live framework version, and inspect its JSON report before publishing.
- `python3 scripts/audit.py` reports editorial and image-source review candidates. Use `--export preview/editorial-review.csv` for the full review queue. Add `--check-images` to check public image URLs over the network.

Work on a development branch, review diffs and keep changes focused. Use the published recipe only after validation and approval.

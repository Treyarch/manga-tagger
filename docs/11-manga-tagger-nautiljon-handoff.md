---
description: List Nautiljon volumes from the series response and fetch details only when the user confirms an issue.
status: active
---

# Manga Tagger — load Nautiljon volumes on demand

The [issue picker](06-select-issue.md) lists Nautiljon volumes on demand and shares its initial selection rules with Comic Vine. The [provider](03-metadata-providers.md), [application shell](04-application-shell.md) and [UI](05-ui-design.md) specifications define the integration. The optional thumbnail map comes from the same series response. The follow-up ideas below are separate work.

## Why this matters

I use Manga Tagger to retrieve French manga metadata from Nautiljon through a self-hosted API wrapper. We've seen intermittent 503 responses and a suspension notice prohibiting automated collection. I want to eliminate unnecessary requests and respect service restrictions. We don't know what triggered any specific suspension.

At commit `b56d05e`, opening **Select Issue** or double-clicking a single-file match fetched the series and every listed volume, even if the user cancelled.

For a 40-volume series, searching once and opening the picker took **42 wrapper metadata requests**. It now takes **two**, one search and one series request. Confirming an issue reads the series again and fetches that volume. These counts exclude cover image downloads. Actual requests to Nautiljon depend on the wrapper and its cache.

**Direct load.** With the right number in the form or filename, select the match and press **OK** or **Enter** to load the series and that volume. Selecting multiple files loads shared series metadata only.

## Building the issue list from the series response

1. Keep the existing Matches actions. Opening **Select Issue** or double-clicking a single-file match calls `GET /v1/series/{slug}` once and builds the entire list from `volumeUrls`.
2. Parse `volumeUrls` using the link rules below. Missing, non-list or entirely unusable `volumeUrls` yields no rows. Keep Matches open and show `No issues available.` A failed series request or a non-object series response remains an error.
3. Keep the `IssueCandidate` shape. For volume 3, return `id="3"`, `number="3"`, `title="Tome 3"` and empty strings for `date` and `summary`. Set `cover` from the optional `volumeThumbnails` map keyed by the exact retained volume URL, otherwise use `""`. For Nautiljon, show the highlighted volume thumbnail when available, fall back to a labelled series cover or the book placeholder, hide the Date column and replace the summary pane with “Volume details are loaded when you confirm your selection.” Comic Vine keeps its Date column and issue previews.
4. Preselect and scroll to the first matching row using the rules below. Opening the Nautiljon picker, moving the highlight, scrolling, and cancelling must make **zero volume requests**. Cancel returns to Matches with its candidates intact.
5. In Issues, **OK**, **Enter** or a double-click confirms the chosen row. The existing load path may read the series again, then request only `GET /v1/series/{slug}/volumes/{number}`. Preserve the volume summary, French release date, rating, number and web link. A volume 404 raises `nautiljon: could not find an issue` and leaves the form unchanged. A successful load respects field locks and fills the form. Saving remains a separate action.
6. Preserve direct **OK** / **Enter** from Matches, multi-file tagging, cancellation and all other provider behavior apart from the shared preselection fix.

### Volume links and series identity

Use the [catalog identity rules](../src/manga_tagger/providers/web_id.py) for both the picker and the volume link stored in `Web`. Cover retrieval later uses the series identified by that link.

- Accept HTTPS links on `nautiljon.com` and `www.nautiljon.com` without credentials. Resolve root-relative paths beginning with a single slash against `https://www.nautiljon.com`. Reject HTTP, other hosts and network-path references such as `//example.org/…`.
- Accept `/mangas/{slug}/volume-{number},{id}.html` and legacy `/mangas/volumes/{slug},{number}.html` only when the slug matches the selected series. The modern trailing ID identifies the page. The picker uses the volume number.
- Accept positive integer numbers only. Normalize leading zeros, preserve source order and keep the first valid link per number. Skip malformed entries individually, including those that raise parsing errors. Never fetch the links to validate them.
- On confirmation, use the first valid link for the chosen number from the series response used for loading. If that link has disappeared but the volume request succeeds, keep the metadata and use the series `sourceUrl` as the existing fallback. Do not retry or look up another volume.

### Initial highlight in both pickers

1. Look for a row matching the nonblank, unmixed form `Number`.
2. If the form number is absent **or has no matching row**, look for the number returned by the existing Python `parse_number` for the archive filename stem.
3. If neither source matches, highlight the first row in catalog order.

Normalize leading zeros on the integer part for comparison and preserve fractional suffixes for Comic Vine. Preselection changes neither form values nor dirty flags.

For example, with form number `42`, filename `Berserk v03.cbz` and rows 1–41, the picker highlights 3. Direct **OK** from Matches still requests 42 and reports the existing error if that volume returns 404. It never silently substitutes 3.

## Configuration

The existing `nautiljon_base_url` and `nautiljon_api_key` settings still default to empty strings. Both are required to use Nautiljon. No new settings or wrapper endpoints are needed.

## Where to look

All paths below are relative to the Manga Tagger repository.

| File | Relevant behavior |
| --- | --- |
| `src/manga_tagger/providers/nautiljon.py` | `list_issues()` uses the series links alone. `load()` requests the chosen volume. |
| `src/manga_tagger/providers/service.py` | `_load_nautiljon()` handles explicit issue IDs, inferred numbers and series-only loads. |
| `ui/src/lib/components/MatchesDialog.svelte` and `ui/src/App.svelte` | Trace `activateRow`, `selectIssue`, `chooseCandidate` and `chooseIssue`. |
| `src/manga_tagger/providers/web_id.py` | Reuse the catalog identity rules for modern and legacy volume links. |
| `src/manga_tagger/providers/query.py` and `ui/src/lib/library.ts` | Use the existing filename parser and compare both preferences with the available rows. |
| `ui/src/lib/components/IssuesDialog.svelte` | Verify preselection, Nautiljon presentation, series cover fallback and confirmation. |
| `tests/test_providers.py` | Check request paths separately for listing and confirmation. |

## Testing

Use mocked HTTP responses and assert the actual requested paths. The UI interaction tests mount the picker with Happy DOM and exercise selection, scrolling, cancellation and confirmation. No live Nautiljon traffic is needed.

For each picker, exercise blank, matching and unmatched form numbers with `Berserk v03.cbz`, then a filename with no number. Check the initial highlight, scroll position and unchanged form. Verify that only Nautiljon hides Date and explains when details load.

Record listing and confirmation paths separately. Simulate a changed series response between them. Check cancellation before the series request and between a confirmed series read and the volume request. Count wrapper metadata calls separately from cover image downloads.

## Acceptance criteria

- [x] A fixture with 40 distinct volume URLs yields 40 rows from one series request and zero volume requests. Fail the test on any unexpected request.
- [x] Modern and legacy links for the same number produce one row. Zero, fractional numbers, malformed links and unrelated hosts cannot displace a valid entry. A missing or invalid list produces no rows.
- [x] For `berserk`, skip an HTTP link and a link for `naruto` even if both precede a valid volume 3 link. Loading `/mangas/berserk/volume-03,42.html` sets `Web` to `https://www.nautiljon.com/mangas/berserk/volume-03,42.html`.
- [x] Both pickers highlight 3 from the filename when the form number is blank or absent from the rows. Form number `02` wins when issue 2 exists. If neither matches, the first row wins.
- [x] The Nautiljon picker shows Issue and Title with the confirmation hint. Comic Vine keeps its existing columns and preview.
- [x] Highlighting and cancelling never load volume metadata. The preview follows the highlighted volume. Older responses without thumbnails and failed images fall back to the series cover.
- [x] Confirming volume 3 requests only volume 3 and applies its metadata. A 404 for that volume still produces the expected error.
- [x] If the second series response omits the volume 3 link and the volume endpoint succeeds, the form receives volume 3 metadata and the series URL without another request.
- [x] Single-file **OK** by number, multi-file series-only tagging and Comic Vine issue selection still work.
- [x] Run `uv run pytest` from the repository root and `npm test` from `ui/`. Report the results and any remaining limitations.

## Follow-up ideas for Manga Tagger

- **Remember confirmed matches.** Reuse a stored Nautiljon series identifier when available. Check the existing `Web` field and `src/manga_tagger/providers/web_id.py` first. Allow corrections for different editions.
- **Reuse local metadata and covers.** Persist successful results by provider, series and volume. Keep remote cover caching bounded and retain the URL checks in `src/manga_tagger/providers/remote_cover.py`. The current `/api/cover` proxy is separate from the wrapper metadata cache.
- **Respect cooldowns.** In `src/manga_tagger/providers/http.py`, preserve `Retry-After` on 429 and 503 responses when present. Show when Nautiljon will be available for another attempt, pause further requests to that provider and allow local work to continue. Avoid automatic retries.
- **Support offline import.** Explore importing a page saved manually from Brave and extracting metadata locally without fetching linked pages or using browser credentials.

## Wrapper context for a separate thread

The wrapper already caches manga searches, series and volumes for seven days, shares identical in-flight requests, serves stale entries during outages and has a circuit breaker. These protections don't eliminate the first lookup of each distinct volume. The 90-day age cache and optional age enrichment concern anime. Manga age advice comes from the series response.

Possible wrapper improvements include longer retention for published volumes, a cache-only mode, metrics separating cache hits from upstream requests, and a shared request budget. None are prerequisites for the issue picker change.

---
description: After a series match, list issues or volumes and load one by picker or by form Number, ComicTagger-style.
status: active
---

# Select Issue

This specification owns listing issues or tankōbon volumes for a selected series candidate, the Matches **Select Issue** action, the Issues dialog, and how `load` resolves an issue by id or by number. It extends [03-metadata-providers.md](03-metadata-providers.md), [04-application-shell.md](04-application-shell.md), and [05-ui-design.md](05-ui-design.md). Archive writes stay in [01-archives-and-comicinfo.md](01-archives-and-comicinfo.md).

## Providers that list issues

| Provider | Lists | Load by issue |
| --- | --- | --- |
| Comic Vine | Yes — issues of the selected volume | Yes — `GET /issue/4000-{id}/` |
| Nautiljon | Yes — tankōbon from series `volumeUrls` | Yes — series load + `GET …/volumes/{number}` |
| MangaDex | No | Series load only (unchanged) |
| AniList | No | Series load only (unchanged) |
| Jikan | No | Series load only (unchanged) |

Unsupported catalogs return an empty issue list and send no request. That is success, not an error.

## IssueCandidate

An `IssueCandidate` has `id`, `number`, `title`, `date`, `cover`, and `summary`, all strings.

| Field | Meaning |
| --- | --- |
| `id` | Comic Vine issue id (decimal digits, no `4000-` prefix), or Nautiljon volume number as a decimal string |
| `number` | Display and match key (`issue_number` or tankōbon number) |
| `title` | Issue or volume title when known, otherwise `""` |
| `date` | `YYYY-MM` when a cover or release month is known, else a four-digit year, else `""` |
| `cover` | Absolute HTTPS cover URL, or `""` |
| `summary` | Plain synopsis (HTML-stripped), or `""` |

A hit with a blank `id` or blank `number` is dropped. Order is API order for Comic Vine and `volumeUrls` order for Nautiljon. An empty list is not an error.

## list_issues

```text
list_issues(provider, series_id, *, title_languages, api_key="", nautiljon_base_url="", nautiljon_api_key="", client, cancel=None) -> list[IssueCandidate]
```

Call order matches `load` for provider name, enabled_providers, blank/illegal `series_id`, Comic Vine key, Nautiljon settings, and `cancel`. MangaDex, AniList, and Jikan return `[]` after those checks and before any HTTP.

### Comic Vine

Paginated `GET https://comicvine.gamespot.com/api/issues/` with `api_key`, `format` `json`, `filter` `volume:{series_id}`, `field_list` `id,issue_number,name,image,cover_date,description`, `limit` `100`, and `offset` starting at `0`. After each page, if more results remain (`number_of_total_results` and page size), raise `offset` by the page size and request again. `cancel` is checked before every request.

Each result becomes an `IssueCandidate`: `id` from `id`, `number` from `issue_number` (trimmed string; integers become decimal text), `title` from `name`, `date` from `cover_date` as `YYYY-MM` when that prefix is present otherwise the four-digit year when present, `cover` from `image` with the same URL preference as search (`super_url`, `medium_url`, `small_url`, `thumb_url`), `summary` from `description` HTML-stripped. HTTP and Comic Vine status rules match search/load.

### Nautiljon

Make one `GET {base}/v1/series/{slug}`. The response must be an object. Missing or non-list `volumeUrls` yields no rows. Use the same volume links for the picker and for `Web` on load, as described in the [on-demand loading handoff](11-manga-tagger-nautiljon-handoff.md).

- Accept HTTPS links on `www.nautiljon.com` and `nautiljon.com` without credentials. Resolve paths beginning with a single slash against `https://www.nautiljon.com`.
- Use the catalog identity rules from [cover retrieval](08-cover-from-provider.md). Accept `/mangas/{slug}/volume-{n},{id}.html` and legacy `/mangas/volumes/{slug},{n}.html` for the selected slug only.
- Skip malformed entries individually. Keep positive integers only, remove leading zeros, and keep the first valid link per number in source order.

Each row has `id` and `number` equal to the normalized number, `title` equal to `Tome {n}`, and empty `date` and `summary`. Look up `cover` in the optional series `volumeThumbnails` map using the exact absolute volume URL retained for that row. Only accept HTTPS Nautiljon volume images under `/imagesmin/manga_volumes/` or `/images/manga_volumes/`. Missing, malformed or unsafe entries leave `cover` blank. Do not borrow artwork from another edition. Listing, highlighting, scrolling and cancelling never request volume details.

## load with issue_id and number

```text
load(provider, match_id, *, filename_stem, title_languages, api_key="", nautiljon_base_url="", nautiljon_api_key="", client, cancel=None, issue_id="", number=None, mode="one") -> dict[str, str]
```

`issue_id` defaults to `""`. `number` defaults to `None` (caller omitted a preferred number). `mode` is the inspector form mode (`one` or `many`) from the load job.

### Unsupported providers (MangaDex, AniList, Jikan)

Behavior is unchanged from [03-metadata-providers.md](03-metadata-providers.md): series `load`, then `Number` from `parse_number(filename_stem)` when that returns a string. `issue_id`, `number`, and `mode` are ignored for resolution (series load always).

### Comic Vine

1. When `issue_id` is non-blank after trim: validate it like a Comic Vine numeric id. Fetch `GET …/api/issue/4000-{issue_id}/` with `field_list` `id,issue_number,name,description,cover_date,site_detail_url,person_credits,volume,image`. Build the patch from the issue: `Series` from `volume.name` when that object has a non-blank name, else the issue `name`; `Title` equals `Series` when the issue has no usable `name`, otherwise the issue `name`; `Number` from `issue_number`; `Summary` from description; dates from `cover_date` (`YYYY-MM-DD` or `YYYY-MM` or year); `Web` from `site_detail_url`; credits from `person_credits` with the same role rules as volume load; `Manga` `No`. Then fetch the parent volume (`match_id`) with the volume load field list and set `Count` from `count_of_issues` when present. Publisher is omitted from the issue payload unless a follow-up is unnecessary — when `volume` includes no publisher, omit `Publisher`. A missing usable series title (neither volume name nor issue name) raises `ProviderResponseError`.
2. When `issue_id` is blank and `mode` is `many`: load the parent volume (`match_id`) only (series/volume patch). Do not resolve or fetch an issue. Preferred `number` is ignored.
3. When `issue_id` is blank and `mode` is `one`: take the preferred number as trimmed `number` when that argument is a non-blank string, else `parse_number(filename_stem)`. When that preferred number is missing, raise `ProviderResponseError` with message `comicvine: could not find an issue`. Call `list_issues` for `match_id`, find the first issue whose `number` equals the preferred number after normalizing leading zeros on the integer part (same rule as `parse_number` storage). When none match, raise `ProviderResponseError` with message `comicvine: could not find an issue`. Then load that issue as in step 1 (`issue_id` = matched `id`), including the parent-volume `Count` fill.

### Nautiljon

1. A non-blank `issue_id` must contain digits with integer value at least `1`. Load the series, then request the volume page for that number. A volume HTTP 404 raises `ProviderResponseError` with message `nautiljon: could not find an issue`. On success, set patch `Number` to that volume number string. Use the first matching valid link in the series response for `Web`. If it disappeared, keep the series `sourceUrl` and the successful volume metadata without additional requests.
2. When `issue_id` is blank and `mode` is `many`: series load only (`volume_number` omitted, `require_volume` false). Preferred `number` is ignored.
3. When `issue_id` is blank and `mode` is `one`: preferred number is trimmed `number` when non-blank, else `parse_number(filename_stem)`. When missing, or not a positive integer string, raise `ProviderResponseError` with message `nautiljon: could not find an issue`. Otherwise behave as step 1 with that number as `issue_id`. Fractional filename numbers fail with could not find an issue on this single-volume OK path.

For Nautiljon Select Issue / single-volume OK-by-number, a volume 404 is an error. Multi-volume Matches OK uses the series-only path (step 2). MangaDex/AniList/Jikan remain series-only on OK for both modes.

## Shell and jobs

`POST /api/jobs/issues` body `{ "provider", "match_id", "filename_stem" }` runs `list_issues` with the same config and client rules as search/load. Progress is `0/1` then `1/1`. The optional anchor `filename_stem` defaults to `""`. Return `parse_number(filename_stem)` or `""` as `filename_number`. Result is `{ "filename_number", "issues": [{ "id", "number", "title", "date", "cover", "summary" }] }`. Job name is `Issues`.

`POST /api/jobs/load` body gains optional `issue_id` (default `""`) and optional `count` (default `""`). The job derives preferred `number` from the form: when form `Number` is non-blank and not mixed, that trimmed value; otherwise `None` so the provider falls back to `parse_number(filename_stem)`. It passes `issue_id`, that `number`, and `mode` into `load`. When `count` is non-blank after trim, the shell sets patch `Count` to that string after the provider returns (the Matches series candidate's issue/volume total).

Search and Issues progress live in the Matches / Issues dialogs, not the header. A failed Issues job leaves Matches open. An empty Issues result is success; the client toasts `No issues available.` and does not open the Issues dialog (or closes it if it was showing a loading state).

| Job | Success toast | Failure toast |
| --- | --- | --- |
| Issues | `No issues available.` when the list is empty; otherwise no toast (Issues dialog opens) | `error_message`, or `Issues failed.` when blank |

Load success still toasts `Metadata loaded.` and clears candidates (and issues) so both dialogs close. A failed load with Matches still open leaves candidates; if Issues was open it stays open until dismiss.

Preferred number for single-volume OK (`mode` `one`): form `Number` when non-blank and not mixed, else filename stem via provider `parse_number`. Multi-volume OK (`mode` `many`) does not require a preferred number for Comic Vine or Nautiljon; those catalogs load series metadata only.

## UI

When the inspector form mode is `one` (one volume selected), Matches footer actions, leading to trailing: secondary **Select Issue**, secondary **Cancel**, primary **OK**.

- **OK** / Enter: start Load for the highlighted series id without `issue_id` (number from form/stem; `count` from that series candidate).
- **Select Issue** / double-click on a series row: start the Issues job for that id. While Issues is queued or running, Matches shows busy (Select Issue and OK disabled) or the client may show the Issues dialog in a loading state; either is acceptable if Cancel on Matches can still dismiss and cancel.

When the form mode is `many` (several volumes selected), Matches omits **Select Issue**. Double-click on a series row acts like **OK**. **OK** / Enter / double-click start Load without `issue_id` so shared series fields batch-fill; Comic Vine and Nautiljon use the series-only path above.

Dismiss Matches clears candidates and issues and cancels a running Search or Issues job started from that flow.

Issues dialog (`IssuesDialog.svelte`), `xl` size, title `{Series} ({Year}) - Select matching issue` using the highlighted candidate's title and year (omit ` (Year)` when year is blank). Lucide `ListOrdered` (or `ScanSearch`) as the title icon. Show a loading spinner with `Loading issues…`, then a cover beside the issue table. Comic Vine shows Issue, Date and Title with a summary below. Nautiljon shows Issue and Title with the hint “Volume details are loaded when you confirm your selection.”

For both providers, match the nonblank unmixed form `Number` first. If absent or unmatched, try `filename_number`. If neither matches, highlight the first row. Ignore leading zeros on the integer part and preserve fractional suffixes. Highlighting leaves form values and dirty flags unchanged. Scroll the issues table so that highlighted row is visible when the list first loads and when arrow keys move the highlight. OK / double-click / Enter starts Load with that `issue_id` and the parent series candidate's `count`. Cancel closes Issues only and returns to Matches with candidates kept.

Cover proxy rules for issue covers match Matches (MangaDex and Nautiljon hosts through `/api/cover`; Comic Vine uses the direct URL). Only the highlighted issue requests an image. When an issue row has a blank `cover`, show the series candidate cover. For Nautiljon also fall back on image failure, label the fallback “Series cover” and show the book placeholder if that fails too. These previews never change the archive.

## Configuration

This specification adds no configuration keys.

## Testing

Hermetic MockTransport tests. Cover at least:

- Comic Vine `list_issues` returns candidates from one or more pages; blank key raises `ProviderUnavailableError` with no request.
- Comic Vine `load` with `issue_id` hits `/issue/4000-…` and sets `Number` from `issue_number`.
- Comic Vine `load` without `issue_id` and `mode` `one` matches preferred `number` (and form-preferred number over stem when the shell passes it); missing or unmatched number raises `ProviderResponseError` (`could not find an issue`).
- Comic Vine `load` without `issue_id` and `mode` `many` hits the volume endpoint only (no issue list or issue fetch).
- Verify 40 Nautiljon rows from one series request, ordered deduplication, malformed and cross-series links, relative links, thumbnail association, blank or malformed maps and failed images. Confirming issue 3 fetches only that volume after the series read. Check the volume fields, missing-link fallback, explicit 404 error and cancellation between requests.
- Nautiljon `load` without `issue_id` and `mode` `many` requests the series only (no volume GET).
- MangaDex, AniList, and Jikan `list_issues` return `[]` with no HTTP.
- Issues job returns `{ "filename_number", "issues": [...] }`; empty list is success.
- Load job passes `issue_id` and `mode` through; preferred number from non-blank form `Number`.
- `preferredIssueId` tries form, filename and first row in order, including a nonblank form number missing from the list.

## Acceptance criteria

- Matches shows **Select Issue** only when one volume is selected. Double-click then opens the issue flow; OK loads by number (or series-only on unsupported catalogs).
- When several volumes are selected, Matches hides **Select Issue**; OK and double-click batch-fill shared series fields (Comic Vine and Nautiljon series-only).
- Comic Vine and Nautiljon can list issues/volumes and load one by id or by preferred number when a single volume is selected.
- MangaDex, AniList, and Jikan return an empty issue list; the client toasts `No issues available.`
- A successful issue or number load merges a form patch and does not write an archive. `Number` comes from the chosen issue/volume when that path ran.
- Cancel checks run before each new HTTP request. Multi-volume save still ignores patch `Number` per the shell shared-field rules.
- A Nautiljon picker opening makes one series call and no volume calls. The highlight shows its matching thumbnail when available. Only confirmation can request the selected volume metadata.
- On arrival, the first match by form number, then filename number, then the first row is highlighted and scrolled into view.

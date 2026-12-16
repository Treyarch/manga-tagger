---
description: Search one catalog, pick a series title, and return a ComicInfo form patch without writing the archive.
status: active
---

# Metadata providers

This specification owns the scrape query, the volume number parsed from a filename, and the five catalogs: MangaDex, AniList, MyAnimeList through Jikan, Comic Vine, and Nautiljon (through a local wrapper API). An accepted match is a form patch. It implements performance rule 8 from [00-project-overview.md](00-project-overview.md), and the cancel check the application shell uses for the scrape clause of performance rule 7.

The core lives in `src/manga_tagger/providers/` and imports without FastAPI and without pywebview. Callers pass `title_languages`, the Comic Vine key, the Nautiljon base URL and API key, an `httpx.Client`, and an optional `cancel` callable. This module does not read the TOML config file, does not open an archive, and does not start a thread.

Archive writes stay in [01-archives-and-comicinfo.md](01-archives-and-comicinfo.md). The window, the provider picker, and which patch keys a multi-volume save keeps belong to the application-shell specification.

## Query and number

`build_query(series, filename_stem)` returns the search string. `parse_number(filename_stem)` returns the tankōbon number or `None`. Both are pure. Neither takes a path.

`filename_stem` is the filename with its extension already removed. This module does not strip `.cbz` or `.cbr`. A non-blank `series` is the query after trimming whitespace. Characters inside that name stay, including digits. `20th Century Boys` stays `20th Century Boys`. A blank or whitespace-only `series` uses the filename stem after the tag and marker removal below.

`parse_number` always reads the filename stem, including when `series` is the query. No marker means `None`, and `load` then omits `Number`.

### Release tags

Tag removal is applied to a working copy of the stem.

1. Trim whitespace.
2. Repeatedly remove a `[`…`]` span whose interior contains neither `[` nor `]`. An empty interior is removed. A `[` with no closing `]` stops this step.
3. Repeatedly remove a `(`…`)` span whose interior contains neither `(` nor `)`, when that interior with whitespace trimmed is a 4-digit year or, case-insensitively, one of `digital`, `digital-hd`, `web`, `c2c`, `raw`, `fixed`, `fr`, `en`, `jp`, `jap`, `vf`, `vo`. Any other parenthetical stays. A `(` with no closing `)` stops this step.
4. Collapse ASCII whitespace to a single space and trim.

Brackets are removed before parentheses, so a parenthetical inside brackets is removed with the brackets.

### Volume marker

On the tag-stripped stem, the first matching suffix wins. Matching is case-insensitive. The pattern must end at the end of the stem. Separators are space, `.`, `_`, and `-`.

| Order | Suffix |
| --- | --- |
| 1 | separator or start, then `volume` or `vol`, optional `.`, optional separators, then the number |
| 2 | separator or start, then `tome`, optional `.`, optional separators, then the number |
| 3 | separator or start, then `v`, optional separators, then the number |
| 4 | separator or start, then `t`, optional `.`, optional separators, then the number |
| 5 | separator or start, then `#`, optional separators, then the number |
| 6 | a separator, then the number |

The number token is digits with an optional fractional part: `\d+(?:\.\d+)?`. Order 6 requires a separator. A stem that is only digits does not match it.

Before that table, a chapter suffix at the end of the tag-stripped stem is removed and does not set a number. Matching is case-insensitive and must end at the end of the stem. Separators are the same. The suffix is: separator or start, then `chapter`, `chapitre`, `chap`, or `ch`, optional `.`, optional separators, then the number token. Longer words are tried first, so `chapter 12` is not read as `ch`. The query remainder drops that suffix the same way a volume suffix is dropped, and `parse_number` returns `None`. The volume table is not applied to what remains.

`vol` is tried before bare `v`, and `tome` before bare `t`, so `vol.2` and `tome 3` are not read as `v` or `t`. A marker such as `c01` has no chapter word and no separator before the digits, so it matches nothing.

The stored number drops leading zeros on the integer part. `01` becomes `1`. `1.5` stays `1.5`. `1.50` stays `1.50`. `0` and `00` stay `0`. `0.5` stays `0.5`.

The query remainder is the tag-stripped stem without that matched suffix, including the separator that belonged to the match. Trailing spaces, `.`, `_`, and `-` are then removed, and ASCII whitespace is collapsed. An empty remainder is the query `""`.

| Stem | Query when `series` is blank | Number |
| --- | --- | --- |
| `[Group] Claymore v02 (Digital)` | `Claymore` | `2` |
| `Claymore Tome 03` | `Claymore` | `3` |
| `Claymore T.01` | `Claymore` | `1` |
| `Foo (Bar) v01` | `Foo (Bar)` | `1` |
| `Monster 01` | `Monster` | `1` |
| `Claymore_Vol_02` | `Claymore` | `2` |
| `20th Century Boys v01` | `20th Century Boys` | `1` |
| `v01` | `""` | `1` |
| `Claymore` | `Claymore` | `None` |
| `Claymore Chapter 12` | `Claymore` | `None` |
| `Claymore Chapitre 03` | `Claymore` | `None` |
| `Claymore Ch.12` | `Claymore` | `None` |

`build_query("20th Century Boys", "20th Century Boys v01")` returns `20th Century Boys`. `parse_number("20th Century Boys v01")` returns `1`.

## Search and load

The caller chooses one provider: `mangadex`, `anilist`, `jikan`, `comicvine`, or `nautiljon`. Any other name raises `ProviderResponseError` and sends no request.

That ordered id tuple is `PROVIDER_IDS` in `providers/constants.py`. Provider
dispatch and configuration defaults import it rather than declaring their own
sets. The TypeScript client mirrors the ids beside its display labels; the
cross-layer contract fixture defined by [04-application-shell.md](04-application-shell.md)
guards that browser boundary.

```text
search(provider, query, *, title_languages, api_key="", nautiljon_base_url="", nautiljon_api_key="", enabled_providers=None, client, cancel=None) -> list[Candidate]
list_issues(provider, series_id, *, title_languages, api_key="", nautiljon_base_url="", nautiljon_api_key="", enabled_providers=None, client, cancel=None) -> list[IssueCandidate]
load(provider, match_id, *, filename_stem, title_languages, api_key="", nautiljon_base_url="", nautiljon_api_key="", enabled_providers=None, client, cancel=None, issue_id="", number=None) -> dict[str, str]
```

A `Candidate` has `id`, `title`, `year`, `credit`, `count`, `summary`, and `cover`, all strings. `id` is the catalog id in decimal digits for AniList, Jikan, and Comic Vine, the MangaDex UUID for MangaDex, and the Nautiljon series slug for Nautiljon. `title` is the preferred series title. `year` is the start or publish year from the search payload when present, otherwise `""`. `credit` is the first author for MangaDex and Jikan, the first staff name for AniList, the publisher name for Comic Vine, and `""` for Nautiljon search hits, otherwise `""`. `count` is an issue or volume count from the search payload when present, otherwise `""`. `summary` is a plain-text synopsis or deck from the search payload when present (HTML-stripped), otherwise `""`. `cover` is an absolute HTTPS image URL from the search payload, or `""` when that URL is missing, blank, or not a string. A missing cover does not drop the candidate.

At most 10 hits are requested. That limit is a constant. A hit with no usable title is dropped. The module then keeps at most the first 10 remaining hits, in API order. An empty list is not an error.

`search` does not call `load`. Listing issues or volumes after a series pick, and loading one by id or by number, belong to [06-select-issue.md](06-select-issue.md). That document owns `IssueCandidate`, `list_issues`, and the `issue_id` / `number` parameters on `load`.

For MangaDex, AniList, and Jikan, `load` fetches one series record and returns the form patch. It adds `Number` when `parse_number(filename_stem)` returns a string. For Comic Vine and Nautiljon, `load` resolves an issue or volume per [06-select-issue.md](06-select-issue.md) and sets `Number` from that issue or volume. Patch keys are ComicInfo element names. A value is a string. A field the catalog does not have is absent, not `""`.

`load` never adds `Pages`, `PageCount`, or `Notes`. `Count` is the catalog's released volume or issue count when that count is known (same sources as search candidate `count`, preferring volumes over chapters). `AgeRating` is set only by Nautiljon when `infos.ageConseille` is non-blank. `CommunityRating` is set only by Nautiljon when a volume page was loaded and its `rating` is a usable number. On series-only loads, `Series` and `Title` are the same preferred title. A record with no usable title raises `ProviderResponseError` and does not return a partial patch.

Resolving a full-size cover URL and filename from a stored ComicInfo `Web` link (for replace/insert cover) is owned by [08-cover-from-provider.md](08-cover-from-provider.md). Search candidate `cover` may stay a thumbnail-sized URL for dialog preview; cover resolve uses the largest available image.

The patch supplies catalog values for an accepted match. The [application shell](04-application-shell.md) formats the inspector’s `Title` from the final issue number and language when merging a numbered single-volume match. It may include `Title`, `Number`, `Count`, `Summary`, `Manga`, `Web`, `Year`, `Month`, and `Day`. `Manga` and `Count` are shared save fields. `Title`, `Number`, `Summary`, `Web`, and dates are not. On a multi-volume save the shell ignores `Number` from this patch and writes each file's `Number` from that file's filename. This module does not call `save_comic_info` or `save_many`. The application shell decides which keys a later save writes.

`match_id` must be non-blank and must not contain `/`, `?`, `#`, or whitespace. AniList, Jikan, and Comic Vine ids must also be decimal digits with no sign and no leading zero unless the id is `0`. MangaDex and Nautiljon ids are not required to be decimal. A bad id raises `ProviderResponseError` before any request. The Comic Vine volume URL adds the `4050-` prefix and the issue URL adds the `4000-` prefix. The stored ids do not include those prefixes. The Nautiljon series id is the series slug (for example `a+town+where+you+live`).

### Call order

`search` does this, and stops at the first step that applies:

1. Unknown provider: `ProviderResponseError`.
2. Provider not in `enabled_providers` (when that list is passed): `ProviderUnavailableError`. The message says the provider is disabled.
3. `query` blank after trim: return `[]`.
4. Comic Vine with `api_key` blank after trim: `ProviderUnavailableError`.
5. Nautiljon with `nautiljon_base_url` or `nautiljon_api_key` blank after trim: `ProviderUnavailableError`.
6. `cancel` is not `None` and returns true: `ProviderCancelledError`.
7. Send the request(s).

`load` and `list_issues` use the same order, except step 3 is a blank or illegal `match_id` / `series_id`, which raises `ProviderResponseError`. An empty search query does not check keys and does not call `cancel`. MangaDex, AniList, and Jikan `list_issues` return `[]` after those checks and send no request.

Callers pass `enabled_providers` from the loaded config. When the argument is omitted, every known provider is treated as enabled (tests and direct calls). An empty list disables every provider.

`cancel` is checked once, immediately before each request. A request already started is not aborted. Comic Vine `list_issues` and issue `load` may send more than one request; Nautiljon `load` may send a series request and a volume request; `cancel` is checked again before each.

## Titles

`title_languages` is walked in order, then the original title. Comparison is exact. `fr` does not match `FR`. An empty list skips straight to the original title. The first non-blank title wins. `LanguageISO` is set only when the rule below names a code.

| Provider | `title_languages` slots | Original title | `LanguageISO` |
| --- | --- | --- | --- |
| MangaDex | Exact key in `attributes.title`, then the same key in `altTitles` in list order | The `originalLanguage` key, looked up the same way. If that is missing, the first non-blank value in `attributes.title` | The code of the chosen entry |
| AniList | `en` is `title.english`. Every other code, including `fr`, has no slot and is skipped | `title.native`, else `title.romaji` | `en` when the English title was chosen. For native, `JP` is `ja`, `KR` is `ko`, `CN` is `zh`, and `TW` is `zh`. Any other country, and a romaji fallback, omit `LanguageISO` |
| Jikan | `fr` is a title whose `type` is `French`. `en` is `English`. Every other code is skipped | `type` `Japanese`, else `type` `Default` | `fr`, `en`, or `ja` for those three types. `Default` omits `LanguageISO` |
| Comic Vine | No language slots. `name` is the title | `name` | Omitted |
| Nautiljon | `fr` is `title`. `ja` is `infos.titreOriginal`. Every other code is skipped | `title` | `fr` when the French title won. `ja` when the original title won through the `ja` slot. Omitted when the original `title` is used as fallback |

MangaDex, AniList, Jikan, and Nautiljon set `Manga` to `YesAndRightToLeft`. Comic Vine sets `Manga` to `No`.

## Shared field rules

Several names are joined with `, ` in API order. A blank name is skipped. The same name is not repeated in one field.

A credit token matches as a whole word. The role text is split on every character that is not a Unicode letter or digit. Comparison is case-insensitive. `art` matches `Art` and `Story & Art`. It does not match `partial`, `starting`, or `artist`.

Summary text is plain. The module does not render Markdown. Given a string, it unescapes HTML entities, replaces U+00A0 with a normal space, removes tags matching `<[^>]*>`, collapses whitespace to a single space, and trims. An empty result omits `Summary`. A non-string omits it.

`Year`, `Month`, and `Day` are decimal strings with no zero padding. Each component is set only when that component is present. `6` stays `6`.

## MangaDex

Base URL `https://api.mangadex.org`. Search is `GET /manga`. Load is `GET /manga/{id}`.

Search query parameters:

- `title` is the query
- `limit` is `10`
- `order[relevance]` is `desc`
- `contentRating[]` is `safe`, `suggestive`, `erotica`, and `pornographic`, repeated
- `includes[]` is `author` and `cover_art`, repeated

Load repeats `includes[]` as `author` and `artist`.

The search body is `data` as a list. The load body is one manga object in `data`, and `result` is `ok`. Anything else on load raises `ProviderResponseError`. A search whose `data` is `[]` returns no candidates. A missing `data` raises `ProviderResponseError`.

| Patch key | Source |
| --- | --- |
| `Series`, `Title` | Preferred title |
| `LanguageISO` | Code of the chosen title |
| `Genre` | Tags whose `attributes.group` is `genre`, in response order. The name is `attributes.name.en` when that string is non-blank, otherwise the first non-blank name. Tags in other groups are ignored |
| `Summary` | `attributes.description`, using `title_languages`, then `originalLanguage`, then `en`, then the first remaining non-blank value. HTML-stripped |
| `Year` | `attributes.year` when it is an integer. Month and day are omitted |
| `Writer` | Relationships of type `author`, `attributes.name` |
| `Penciller`, `CoverArtist` | Relationships of type `artist`, `attributes.name`. Both keys receive that same list. Authors are not copied into either key |
| `Web` | `https://mangadex.org/title/{id}` |
| `Count` | `attributes.lastVolume` when that string is a non-blank decimal integer |
| `Manga` | `YesAndRightToLeft` |

`Publisher` is omitted. A relationship with no `attributes` is skipped. The candidate uses `attributes.year` for `year`, the first author name for `credit`, `attributes.lastVolume` for `count` when that string is a non-blank decimal integer, and `attributes.description` (same language preference as load Summary, HTML-stripped) for `summary`. The candidate cover is `https://uploads.mangadex.org/covers/{mangaId}/{fileName}.256.jpg` from a `cover_art` relationship whose `attributes.fileName` is a non-blank string. When several cover arts are included, a cover whose `volume` is null or blank is preferred; otherwise the first usable cover art in response order is used.

## AniList

Search and load are `POST https://graphql.anilist.co` with `Content-Type: application/json` and `Accept: application/json`. The body is `{"query": ..., "variables": ...}`.

Search:

```graphql
query ($search: String) {
  Page(page: 1, perPage: 10) {
    media(search: $search, type: MANGA, sort: SEARCH_MATCH) {
      id
      title { romaji english native }
      coverImage { large }
      startDate { year }
      volumes
      chapters
      description
      staff(perPage: 1, sort: RELEVANCE) {
        edges { node { name { full } } }
      }
    }
  }
}
```

Load:

```graphql
query ($id: Int) {
  Media(id: $id, type: MANGA) {
    id
    title { romaji english native }
    description
    genres
    siteUrl
    volumes
    countryOfOrigin
    startDate { year month day }
    staff(perPage: 25, sort: RELEVANCE) {
      edges { role node { name { full } } }
    }
  }
}
```

HTTP 200 with a non-empty `errors` array raises `ProviderResponseError`. Search uses `data.Page.media`. `null` or `[]` returns no candidates. Load uses `data.Media`. `null` raises `ProviderResponseError`.

| Patch key | Source |
| --- | --- |
| `Series`, `Title` | Preferred title |
| `LanguageISO` | From the title rule |
| `Genre` | `genres` joined in list order |
| `Summary` | `description`, HTML-stripped. AniList has one description, not one per language |
| `Year`, `Month`, `Day` | `startDate` components that are integers |
| `Writer` | Staff whose role has the whole word `story` or `creator` |
| `Penciller`, `CoverArtist` | Staff whose role has the whole word `art`, `artist`, `illustration`, or `illustrator`. Both keys receive that same list |
| `Web` | `siteUrl` |
| `Count` | `volumes` when that integer is present |
| `Manga` | `YesAndRightToLeft` |

`Publisher` is omitted. One role can fill both credit groups. `Story & Art` is `Writer`, `Penciller`, and `CoverArtist`. The candidate uses `startDate.year` for `year`, the first staff name for `credit`, `volumes` when that integer is present otherwise `chapters` for `count`, and `description` (HTML-stripped) for `summary`. The candidate cover is `coverImage.large` when that string is non-blank.

## Jikan

Search is `GET https://api.tenrai.org/v1/manga` with `q`, `limit` `10`, and `sfw` `false`. Load is `GET https://api.tenrai.org/v1/manga/{id}/full`. That host is a Jikan v4-compatible public API. The historical `api.jikan.moe` base is not used.

Search reads `data` as a list. Load reads `data` as one object. A missing load `data`, or load `data` that is not an object, raises `ProviderResponseError`. Search `data` of `[]` returns no candidates.

| Patch key | Source |
| --- | --- |
| `Series`, `Title` | Preferred title from `titles` |
| `LanguageISO` | From the title rule |
| `Publisher` | `serializations[0].name` when that list is non-empty and the name is non-blank |
| `Genre` | `genres[].name` in list order. Themes, demographics, and explicit genres are not included |
| `Summary` | `synopsis`, HTML-stripped |
| `Year`, `Month`, `Day` | `published.prop.from` components that are not null. A missing `published`, `prop`, or `from` omits all three |
| `Writer` | `authors` whose `type` has the whole word `story` |
| `Penciller`, `CoverArtist` | `authors` whose `type` has the whole word `art` or `artist`. Both keys receive that same list |
| `Web` | `url` |
| `Count` | `volumes` when that integer is present |
| `Manga` | `YesAndRightToLeft` |

`Story & Art` fills `Writer`, `Penciller`, and `CoverArtist`. The candidate uses `published.prop.from.year` for `year`, `authors[0].name` for `credit`, `volumes` when present otherwise `chapters` for `count`, and `synopsis` (HTML-stripped) for `summary`. The candidate cover is `images.jpg.image_url`, or `images.jpg.small_image_url` when the full URL is missing or blank.

## Comic Vine

Search is `GET https://comicvine.gamespot.com/api/search/` with `api_key`, `format` `json`, `resources` `volume`, `query`, `limit` `10`, and `field_list` `id,name,start_year,publisher,image,count_of_issues,deck,description`.

Volume load (used when building series context for credits that only appear on the volume, and to read `count_of_issues` for `Count` on an issue load) is `GET https://comicvine.gamespot.com/api/volume/4050-{id}/` with `api_key`, `format` `json`, and `field_list` `name,start_year,publisher,description,deck,site_detail_url,person_credits,count_of_issues`.

Issue list and issue load are defined in [06-select-issue.md](06-select-issue.md). A blank key raises `ProviderUnavailableError` before any Comic Vine request. The message says the Comic Vine API key is not set.

HTTP 200 is still an error when `error` is not `OK` or `status_code` is not `1`. Search `results` of `null` or `[]` returns no candidates. Load `results` must be an object. `null` or a list raises `ProviderResponseError`.

| Patch key | Source |
| --- | --- |
| `Series`, `Title` | `name` |
| `Publisher` | `publisher.name` when `publisher` is an object and the name is non-blank |
| `Summary` | `description` after HTML stripping. When that is empty, `deck` after HTML stripping |
| `Year` | `start_year` when it is present. An integer becomes its decimal string. A string is trimmed, and a blank string is omitted. Month and day are omitted |
| `Web` | `site_detail_url` |
| `Count` | `count_of_issues` when that integer is present |
| `Writer` | `person_credits` whose role piece is `writer` |
| `Penciller` | Role piece `penciler`, `penciller`, or `artist` |
| `Inker` | Role piece `inker` |
| `CoverArtist` | Role piece `cover` or `cover artist` |
| `Manga` | `No` |

`LanguageISO` is omitted. A role is split on commas. Each piece is trimmed and compared case-insensitively, as a whole piece. `writer, artist` fills `Writer` and `Penciller`. It does not fill `CoverArtist`. `artist` is not copied into `CoverArtist`. The candidate uses `start_year` for `year`, `publisher.name` for `credit`, `count_of_issues` for `count`, and `deck` (or `description` when deck is empty) HTML-stripped for `summary`. The candidate cover is `image.super_url`, or `image.medium_url`, or `image.small_url`, or `image.thumb_url`, taking the first non-blank in that order.

## Nautiljon

Nautiljon is reached through a separate wrapper API. The caller passes `nautiljon_base_url` (absolute origin, trailing slash optional) and `nautiljon_api_key`. Every request sets header `X-Api-Key` to that key. A blank base URL or blank API key raises `ProviderUnavailableError` before any request. The message names the missing setting: `The Nautiljon base URL is not set` or `The Nautiljon API key is not set`. When both are blank, the base URL message wins.

Search is `GET {base}/v1/search` with query `q`. A multi-file Matches load requests only `GET {base}/v1/series/{slug}`. A single-file load resolves the explicit issue, form number or filename number as defined in [06-select-issue.md](06-select-issue.md). A missing or invalid number, including a fraction such as `1.5`, raises `ProviderResponseError` before any request. With a positive integer number, load requests the series and then `GET {base}/v1/series/{slug}/volumes/{number}`. A volume HTTP 404 raises `ProviderResponseError` with `nautiljon: could not find an issue`. No partial patch is returned.

The base URL is trimmed and has a trailing `/` removed before paths are joined. The slug in the path is the `match_id` (percent-encoded path segment).

Search reads `results` as a list. Missing or non-list `results` raises `ProviderResponseError`. `[]` returns no candidates. A hit without a usable title or without a slug parsed from `url` is dropped. The slug is the path segment of `/mangas/{slug}.html` on the result `url`.

Load series requires a JSON object with a non-blank `title`. Anything else raises `ProviderResponseError`.

| Patch key | Source |
| --- | --- |
| `Series`, `Title` | Preferred title |
| `LanguageISO` | From the title rule |
| `Summary` | Series `synopsis`, HTML-stripped. When a volume page was loaded and its `description` is non-blank after HTML stripping, that text replaces the series synopsis |
| `Publisher` | `infos.editeurVf`, else `infos.editeurVo` |
| `Year` | `infos.anneeVf` when that string is a non-blank year. Else a 4-digit year found in `infos.origine`. When a volume page was loaded and `releaseDateVf` matches `DD/MM/YYYY`, that date sets `Year`, `Month`, and `Day` (overwriting series year) |
| `Genre` | `infos.genres` then `infos.themes`, joined in that order |
| `Writer` | `infos.auteurs` names with a trailing ` (…)` role suffix removed |
| `Penciller`, `CoverArtist` | `extra.Dessinateur` when that string is non-blank. Both keys receive that same value |
| `AgeRating` | `infos.ageConseille` when non-blank |
| `CommunityRating` | Volume `rating` on Nautiljon’s /10 scale as a decimal string (for example `8.45`) when a volume page was loaded and `rating` is a number. Omitted when `rating` is null or missing |
| `Web` | For a loaded volume, the first valid link for that series and number in `volumeUrls`, resolved to an absolute HTTPS link per [06-select-issue.md](06-select-issue.md). Otherwise keep series `sourceUrl` |
| `Count` | Series `issues` when that integer is present |
| `Manga` | `YesAndRightToLeft` |

`Translator` is omitted. `infos` and `extra` that are not objects are treated as empty. List fields that are not lists are skipped. The candidate uses `dateVo` for `year`, `""` for `credit` (search hits have no auteur list), `issues` for `count`, `description` (HTML-stripped) for `summary`, and `cover` when that string is a non-blank absolute HTTPS URL.

## HTTP

Every request sets `User-Agent` to `manga-tagger`, including when the client already has another default. The module does not build a client and does not set a timeout. The application shell builds the client with a 15 second timeout. Tests pass their own client.

There is no sleep and no retry. `httpx.TransportError`, including timeouts, raises `ProviderTimeoutError`. An HTTP response is not a transport error. Status 429 raises `ProviderRateLimitError` before the body is read as a success. Any other status of 400 or higher, a body that is not JSON, and a JSON body that fails the rules above raise `ProviderResponseError`.

## Errors

| Exception | When |
| --- | --- |
| `ProviderUnavailableError` | The provider is `comicvine` and `api_key` is blank, or the provider is `nautiljon` and `nautiljon_base_url` or `nautiljon_api_key` is blank. The message names the missing setting. No request is sent |
| `ProviderCancelledError` | `cancel` returns true immediately before a request. That request is not sent |
| `ProviderTimeoutError` | The client raises `httpx.TransportError` |
| `ProviderRateLimitError` | The response status is 429 |
| `ProviderResponseError` | The provider name is unknown, `match_id` is illegal, the status is a different HTTP error (including a required Nautiljon volume 404), Comic Vine reports failure, or the body has no usable record |

All of these are subclasses of `ProviderError`. `ProviderRateLimitError`, `ProviderTimeoutError`, and `ProviderResponseError` name the provider in the message. None of them write a file.

An empty candidate list is not an exception.

## Configuration

This specification adds no configuration keys of its own.

`title_languages`, `comicvine_api_key`, `nautiljon_base_url`, and `nautiljon_api_key` are arguments. Their defaults remain those in [00-project-overview.md](00-project-overview.md): `["fr", "en"]` and `""` for each string key. The result limit of 10, the `User-Agent` `manga-tagger`, and the shell timeout of 15 seconds are not TOML keys.

`httpx` is the HTTP library. It is added to `pyproject.toml` when this specification is implemented.

## Testing

Tests are hermetic. They do not use the network, do not sleep, and do not read the developer’s config, index, or library. They do not open `src/Claymore/`. Provider bodies are JSON fixtures under `tests/fixtures/providers/` or responses built in the test. The HTTP client is an `httpx.Client` with `httpx.MockTransport`. Tests record the requests that transport saw.

Cover at least:

- The query and number table above, including `Foo (Bar) v01` keeping `(Bar)`, `build_query("20th Century Boys", "20th Century Boys v01")` leaving the series text intact while `parse_number` returns `1`, and `Claymore Chapter 12`, `Claymore Chapitre 03`, and `Claymore Ch.12` returning query `Claymore` and number `None`.
- `search` with query `""` or `"   "` returns `[]` and the transport sees no request, including for `comicvine` with a blank key.
- A MangaDex fixture whose `title` has `fr` and `en` yields `Series` and `Title` `fr` when `title_languages` is `["fr", "en"]`, and `LanguageISO` `fr`. With only `ja` under `originalLanguage`, the title is that Japanese title and `LanguageISO` is `ja`. `Manga` is `YesAndRightToLeft`. A genre tag is included and a theme tag is not. An author is `Writer`. An artist is both `Penciller` and `CoverArtist`. No artist omits both, and the author is not copied. `Publisher` is absent. `Count` is `attributes.lastVolume` when that count is present.
- An AniList fixture with `english` and `native`, and `title_languages` `["fr", "en"]`, uses the English title and `LanguageISO` `en`. A fixture with only `native` and `countryOfOrigin` `JP` uses the native title and `LanguageISO` `ja`. A romaji-only fixture omits `LanguageISO`. A staff role `Story & Art` fills `Writer`, `Penciller`, and `CoverArtist`. A role `Partial coloring` fills none of those credit fields. A role `Artist` fills `Penciller` and `CoverArtist` and does not fill `Writer`. `Publisher` is absent. `Manga` is `YesAndRightToLeft`. Load requests `volumes` and sets `Count` from that integer when present.
- A Jikan fixture with title types `French` and `English` uses the French title and `LanguageISO` `fr`. `serializations[0].name` is `Publisher`. `genres` are joined in order and a theme is not included. `published.prop.from` of year `2001`, month `6`, day `null` sets `Year` `2001` and `Month` `6` and omits `Day`. An author type `Story & Art` fills `Writer`, `Penciller`, and `CoverArtist`. An author type `Partial` fills none of those credit fields.
- A Comic Vine load sets `Manga` to `No`, omits `LanguageISO`, uses `description` over `deck`, and maps `writer, artist` to `Writer` and `Penciller` but not `CoverArtist`. A role `cover` sets `CoverArtist`. A blank `api_key` raises `ProviderUnavailableError`, the message says the Comic Vine API key is not set, and the transport sees no request. A JSON `status_code` other than `1` raises `ProviderResponseError`.
- A Nautiljon search fixture yields a candidate whose `id` is the series slug from `url`, with `year` from `dateVo`, `credit` `""`, `count` from `issues`, and `cover` from the cover URL. Search sends `X-Api-Key`. A blank base URL or blank API key raises `ProviderUnavailableError` with the matching message and the transport sees no request.
- A Nautiljon load with `title_languages` `["fr", "en"]` uses `title`, sets `LanguageISO` `fr`, `Manga` `YesAndRightToLeft`, `Publisher` from `editeurVf`, `Writer` from stripped `auteurs`, and both `Penciller` and `CoverArtist` from `extra.Dessinateur`. `AgeRating` comes from `ageConseille`. Filename stem `Berserk v01` includes `Number` `1`, requests the volume endpoint, prefers the volume `description` for `Summary` and `releaseDateVf` for `Year`/`Month`/`Day`, sets `CommunityRating` from volume `rating` when present, sets `Count` from series `issues`, and sets `Web` to the matching `volumeUrls` entry for that number. Volume HTTP 404 raises could not find an issue on the resolve path.
- `load` with filename stem `Claymore v02` includes `Number` `2` and includes `Count` when the catalog reports a released count. `load` with stem `Claymore` omits `Number`. `Title` equals `Series`.
- Summary `<p>Hello&nbsp;there</p>` becomes `Hello there`.
- Status 429 raises `ProviderRateLimitError`. A transport that raises `httpx.ConnectError` raises `ProviderTimeoutError`.
- `load` whose `cancel` returns true raises `ProviderCancelledError` and the transport sees no request.
- Provider name `other` raises `ProviderResponseError` and the transport sees no request.
- `search` and `load` have no archive path argument. A test that calls them writes nothing in a temporary directory.
- Search candidates include `cover` when the fixture has a usable image URL (MangaDex cover art file name, AniList `coverImage.large`, Jikan `images.jpg`, Comic Vine `image`, Nautiljon `cover`), and `cover` is `""` when that URL is absent. MangaDex search requests `includes[]=cover_art`. AniList search requests `coverImage { large }`, `volumes`, `chapters`, and `description`. Comic Vine search `field_list` includes `image`, `count_of_issues`, `deck`, and `description`.
- Search candidates expose structured `year`, `credit`, `count`, and `summary` from the search payload when those values are present, and `""` when absent.
- Remote cover downloads allow `uploads.mangadex.org`, `www.nautiljon.com`, and `nautiljon.com`.
- Issue list and load-by-issue cases are covered in [06-select-issue.md](06-select-issue.md).

## Acceptance criteria

- The caller selects one of MangaDex, AniList, Jikan, Comic Vine, or Nautiljon. Search returns at most 10 candidates. An empty query returns no candidates and sends no request.
- Each candidate has `id`, `title`, `year`, `credit`, `count`, `summary`, and `cover` as strings. `cover` is an absolute HTTPS URL or `""`. A missing cover does not drop the hit.
- The query is the trimmed `Series` when that value is non-blank, without removing numbers from it. Otherwise it is the filename stem after release tags and one volume suffix. The locked stem table produces those queries and numbers.
- `load` returns a form patch and does not write an archive. For series-only providers, `Title` and `Series` are the same preferred series title and `Number` comes from the filename when present. For Comic Vine and Nautiljon, issue or volume resolve sets `Number` per [06-select-issue.md](06-select-issue.md). `Count` is the catalog's released volume or issue count when known. `Web` is the issue or volume page URL when the catalog has one (Comic Vine issue `site_detail_url`, Nautiljon matching `volumeUrls` entry), otherwise the series page URL.
- French, then English, then the original title, following `title_languages`. AniList has no French title slot, so `fr` is skipped there. Comic Vine uses its single name and omits `LanguageISO`. Nautiljon maps `fr` to the site title and `ja` to `titreOriginal`.
- MangaDex, AniList, Jikan, and Nautiljon set `Manga` to `YesAndRightToLeft`. Comic Vine sets `Manga` to `No`.
- A blank Comic Vine key, or a blank Nautiljon base URL or API key, fails before any request with a message that names the missing setting. A timeout, a connection failure, or HTTP 429 raises the matching provider error. No call sleeps or retries.
- `cancel` returning true before a request sends no request. A network result is not an archive write.
- Select Issue listing and load-by-issue or load-by-number follow [06-select-issue.md](06-select-issue.md).

## Open questions

All resolved. Recorded here so they are not re-opened.

- **What does a match fill?** Series-level fields by default. `Title` is the preferred series title on series-only loads. Comic Vine and Nautiljon can fill from a chosen issue or volume; `Number` then comes from that issue or volume. On MangaDex, AniList, and Jikan, `Number` still comes from the filename. `Count` is the catalog's released volume or issue count when known. `Web` prefers the issue or volume page URL when the catalog has one.
- **How many catalogs are searched at once?** One. The caller passes the provider id.

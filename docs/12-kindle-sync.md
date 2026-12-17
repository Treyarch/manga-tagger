---
description: Detect a connected Kindle, open its documents folder, and transfer or remove converted volumes.
status: active
---

# Kindle transfers

## Scope

Transfers are explicit and one-way. The local CBZ or CBR stays intact.
Connecting a Kindle never copies or removes books. Changes in one library
never automatically propagate to the other. The [project overview](00-project-overview.md)
excludes automatic synchronization.

## First milestone

Before building the full UI, create a small synthetic manga with a distinct
cover, numbered pages and a labelled double-page spread. Convert it to KFX
and transfer it under a unique name to the target Kindle. Use no personal
archives for this test. Verify the copied bytes, safely release the device
and check the cover, legibility, page turns and spread order in the Kindle
reader. Record the results before choosing the converter. A successful
copy alone cannot establish that the reader displays the book correctly.

## Connection and navigation

Detect a Kindle over USB and automatically mount its storage to access
`documents`. Keep **Kindle** in the sidebar dropdown even when disconnected.
Show the connection state, and offer available storage and safe eject
when connected.

The first release targets Linux and supports both MTP and older USB
mass-storage Kindles. Isolate device access from conversion and UI code.
The first physical test targets the 2024 Kindle Basic (11th generation)
over MTP. Detect the model and select its Kindle profile automatically.
Keep profiles separate from transfer behavior so other models can use
their own screen resolutions and display settings.

Cache the last connected Kindle's inventory and covers locally. While
offline, label that view **Disconnected** and disable device actions.
Refresh the inventory automatically on reconnection. Always bind transfers
and retries to the intended device. Cached information never authorizes
a write, replacement or removal.

**Refresh Kindle** immediately rescans the selected device and replaces
both the visible inventory and the offline snapshot, even when no books
remain. While the scan runs, show **Refreshing…** and disable repeated
requests. On completion, report the number of books added or removed by
filename, or confirm that the book list is unchanged. Show errors or a
disconnected message if the scan cannot complete. Preserve the last saved
inventory when disconnected. Ignore older status requests that finish
after the refresh starts.

The **My library** heading becomes a dropdown with a chevron and a check
beside the active library. Always label the device row **Kindle**. Show a
small dot after the name in the menu and in the sidebar heading when
Kindle is selected. Keep **My library** free of device indicators.

| Device state | Dot | Tooltip and accessible label |
| --- | --- | --- |
| Selected and accessible | Green | Connected |
| Startup or no device | Gray | Disconnected |
| Multiple devices awaiting selection | Gray | Choose a Kindle |
| Device detection, access, inventory scan or status check failed | Red | Connection error |

Keep the last known dot while checking or refreshing. A connection error
takes precedence over a pending choice. A failed transfer alone leaves the
connection indicator unchanged. Keep the explicit **Disconnected** text
in the offline sidebar and shelf.

**Kindle** switches the sidebar and main pane to
the device, with list and cover grid views. Switching back restores the
previous local location. Switching libraries uses the existing unsaved
changes prompt or the user's automatic save preference.

The Kindle inspector is read-only. Show the cover, title, series, volume,
file size and transfer status. Offer **Remove from Kindle** for managed
books and **Show in My library** when a local counterpart is known.

## Sending and removing books

**Send to Kindle** works on one or more selected volumes. **Send series to
Kindle** on a series header sends that visible group. The folder context
menu sends the volumes in the folder. When a CBR and CBZ represent the
same volume, prefer the CBZ and show the CBR as skipped.

Use saved archive metadata. For unsaved edits to a volume being sent,
offer **Save and send**, **Send saved version** or **Cancel**. The second
option keeps the draft intact. Before starting conversion, show the selected
volumes, target Kindle, available space, reading direction, skips and
replacements in a confirmation dialog. Start with advanced settings collapsed.

In **My library**, show the status for the connected device.

| Status | Indicator | Default when sending a series |
| --- | --- | --- |
| No known copy | None | Send |
| On Kindle | Kindle icon | Skip |
| Updated locally | Kindle icon with an amber dot | Skip |

Offer a missing-only transfer. A saved change to the cover or metadata
marks the volume as updated locally. Require **Update on Kindle** for
an updated volume or **Replace on Kindle** for an explicit retransfer.

Show all recognizable books under `documents`. Distinguish managed books
from other books. Only books identified as transferred by Manga Tagger
are eligible for removal. Confirm removal for both single and multiple
selections. Removing Kindle copies leaves the local archives intact.

## Transfer queue

Show a compact progress indicator at the bottom of the sidebar in both
libraries. Include the current volume, completed count, total and progress
bar. Open the full queue from that indicator to see per-volume progress,
errors, cancellation and retry controls.

Use a dedicated background queue. Keep browsing and edits to unrelated
volumes available. Protect the active source from modification during
conversion. Recheck queued sources before conversion. Updating the queue
or refreshing device status must preserve open drafts.

Check available space before starting and after each conversion when the
actual output size is known. Include the space needed to protect an
existing book during replacement. Pause on insufficient space, allow
the user to remove managed books and offer a retry.

On close or eject during a transfer, offer **Wait for completion**,
**Cancel transfers and continue** or **Go back**. Wait for any active
device write to reach a safe stopping point and finish cleanup before
closing or releasing the device. Report a failed release to the user.

Preserve completed transfers on disconnect. Mark interrupted volumes and
offer **Retry remaining** after reconnecting the same device. Clean up
only incomplete files that can be identified as the app's own. Never
resume transfers automatically.

## Conversion

Target a fixed-layout KFX book per volume. Use
[Kindle Comics KFX Gen](https://github.com/Exhen/kckfxgen) as an external
tool. The [setup instructions](../README.md) pin the tested revision. The application wheel does not bundle it.

- Use the ComicInfo `Manga` field for reading direction. Apply the direction
  to native page turns and to the order of the halves of a split spread.
  For right-to-left manga, show the right half first. Preserve the sequence
  of source pages. Default to right-to-left when direction is unspecified.
- Scale oversized pages down to fit the Kindle profile, preserving aspect
  ratio. Optimize grayscale for monochrome screens. Split two-page spreads
  into individual pages.
- Convert in temporary local storage. Verify the transferred book before
  cleaning up. Discard temporary output after success, failure or cancellation.
  Keep no persistent cache of converted books by default.

## Device storage

Group copies by series under `documents/Manga Tagger/`. For example,
`documents/Manga Tagger/Claymore/Claymore v01.kfx` is the first Claymore
volume. Fall back to the original filename stem and parent folder for
untagged books.

Keep a [transfer manifest](adr/0001-kindle-transfer-manifest.md) on the
Kindle alongside the collection. Record book identifiers, filenames and
fingerprints to recognize managed copies across renames, reinstalls and
different computers. A matching name or location alone does not establish
that a book is managed.

### Safe updates and removal

Before removal or replacement, check the device file against the manifest.
Treat a changed file as unmanaged. Protect existing books if the manifest
is missing or corrupt. Never infer ownership from a cached inventory,
series title or filename.

Keep the original recoverable until the replacement has been transferred
and verified at its final location. Apply the same recovery requirement to
the manifest. Do not rely on an atomic overwrite over MTP. Stage the new
copy separately and retain recovery information across a disconnect.
If a safe replacement cannot be completed, report the failure and preserve
the recoverable copy.

On MTP, give each hidden staging file the final extension of its destination
(`.json` for the manifest and `.kfx` for the book). The tested Kindle accepts
a rename within an extension but rejects changing it with the libmtp error
“could not set object string”. Exclude temporary book names from the inventory.
During recovery, remove only staging paths recorded for the device and
destination, including legacy `.part` names. On success discard the local
journal without unlinking old names. During recovery, confirm each staging
name in a fresh directory listing before removing it. GVfs can still resolve
a renamed object's old path to the published book. Mass storage retains
`.part` staging.

## Configuration

Settings offers a Kindle profile override, defaulting to automatic detection.
The transfer dialog offers a reading direction override, defaulting to the
volume's ComicInfo value with right-to-left as the fallback.
Offline inventory and cover caching are enabled by default. Converted
books are temporary even when the offline inventory is available.

## Testing

Use temporary libraries and a simulated device for detection, mounting,
conversion, transfer and removal. Exercise a failed conversion and a
disconnect during a transfer. Verify that local archives remain intact.
Cover disconnected and connected navigation, returning to the previous
local folder, batch cancellation, and safe eject. Test that the backend
rejects removal of an unmanaged book even when the UI is bypassed.
Check the dot, tooltip and accessible label in the menu and heading for
each device state, including a refresh in progress and a failed transfer.

Test automatic profile selection and overrides, both reading directions,
spread order, page scaling, grayscale conversion and temporary file cleanup.
Cover missing-only transfers, explicit replacement and a matching filename
without a transfer record. Use a fake converter for automated tests.

Test visible series versus folder scope, CBR/CBZ duplicates, untagged
archives, all three draft choices and the read-only inspector. Exercise
browsing during conversion, disconnect and retry without resending successes.
Check the manifest against a fresh local index, a renamed source, a changed
cover and an unrelated file at the previous destination.

Simulate an MTP device that rejects any extension change on rename. Verify
that a book and its record can be sent, replaced, and removed. Interrupt
both uploads and check recovery, including old `.part` journals.
Test manual removal outside the app followed by a refresh. Cover an empty
result, unchanged books, disconnection, repeated clicks, an earlier poll
finishing late and the offline inventory after restarting.
Simulate MTP and mass storage. Exercise offline browsing, switching to a
different device, missing or corrupt manifests, low space before and after
conversion, and failure at each step of updating a book and its manifest.
Verify that the original remains recoverable and unrecognized files stay
untouched. Test active and queued source edits, draft preservation, all
three close and eject choices, and failure to release the device.

For the converter evaluation, open representative converted volumes on
the physical Kindle. Check that the library lists each book, the pages
render, page turns follow the chosen direction and spreads read in order.

## Acceptance criteria

- Connecting a Kindle makes its documents available automatically without
  transferring anything. The user can check free space and safely eject.
- The Kindle row and selected Kindle heading show the same connection dot
  and expose its meaning to screen readers. Returning to **My library**
  restores the local location and removes the dot from the heading.
- Refresh gives progress and completion feedback. A file removed from the
  device disappears from the refreshed shelf and the offline inventory.
- Offline browsing shows the last inventory and covers with device actions
  disabled. Reconnection refreshes the inventory.
- Single, multiple and whole-series transfers show progress and can be cancelled.
- A transferred volume opens on the target Kindle with the selected reading
  direction and correctly ordered spread halves.
- The local shelf marks transferred volumes for the connected device.
  Sending the series again skips those copies by default.
- A saved local edit shows an amber dot until the user updates the copy.
- The user can browse and edit unrelated volumes during conversion. The
  queue is accessible in both views and pauses when space runs out.
- Closing or ejecting during transfer offers a safe wait or cancellation.
  Reconnection offers a retry without silently resuming a transfer.
- A failed replacement leaves a recoverable book. A changed device file
  or invalid manifest cannot authorize removal or replacement.
- A second installation recognizes managed books from the Kindle.
- Verified transfers leave no converted book in local storage.
- Existing books are visible in both views. Only managed books can be
  removed, and removal leaves the local volume intact.

## Device evaluation

The single-file CLI at revision `29200c9` failed with an unexpected debug
argument. Revision `9cd9947` generated a four-page synthetic KFX with an
embedded cover. The 340,043-byte file matched after MTP readback on the
target Kindle. The user confirmed the cover, four readable pages, spread order and RTL page turns. Keep the converter external
and pin the validated revision in the setup instructions.

The 0.4.1 transfer test reproduced a libmtp rename failure on this Kindle.
With extension-preserving staging and no stale-path cleanup after success,
the full queue sent a synthetic KFX, verified its contents and cover after
an inventory refresh, and removed the test copy.

## Integration

Use `kindle_profile` in TOML and the configuration API. Values are `auto`
(default), `basic`, `paperwhite`, `scribe` and `colorsoft`. The external
converter is installed separately under the user data directory or selected
by the `MANGA_TAGGER_KFX` environment variable pointing to its CLI executable.
The desktop discovers devices through Linux volumes. Device IDs identify
destinations without putting raw USB serial numbers into the UI.

The local API exposes device state, covers, queue progress and a transfer
preview under `/api/kindle`. Confirmations bind to the preview and device.
The backend validates indexed sources, exclusions and device-relative
destinations and serializes device writes. Track managed copies with a
manifest made of individual records alongside the books. Add and verify a
new copy and record before retiring any older pair. This avoids overwriting
a shared manifest or assuming atomic moves on MTP. Only verified copies
are eligible for deletion. Preserve conflicts for review.

Each manifest record uses the KFX filename plus `.json`. A replacement
may use a unique filename suffix to keep both copies recoverable until
verification. The title shown in the reader remains the volume title.
The local cache under `kindle/` beside the index holds the latest inventory,
thumbnails and a staging journal for interrupted writes. Books without a
managed record display a filename and placeholder. The retry queue lives
for the desktop session.

## Safeguards

- For an unknown Kindle model, allow browsing and require a profile choice
  before conversion. When several devices are present, require a destination
  choice before sending.
- Skip ambiguous matches and filename conflicts with an explanation. Never
  silently merge different editions or overwrite another book.
- If a queued source changes after confirmation, flag it for review before
  sending. Continue with unrelated volumes.

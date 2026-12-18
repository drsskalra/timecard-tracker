# Time Card Tracker - fix pass (2026-12-18)
OneDrive sync (MSAL/Graph, same client id and file) and offline storage are kept; fixes below.
Deploy: replace index.html AND add sw.js in the same folder (GitHub Pages root). Bump nothing else.

## Bugs fixed
1. Offline caching never started: service worker was a blob: URL (rejected by browsers). Now ./sw.js (app shell + XLSX/MSAL cached; Graph/login never intercepted; notification click handler).
2. Week keys used UTC dates -> evening/non-US-timezone entries saved under the wrong week. Local dates + one-time migration merging duplicate keys.
3. Editing a past week overwrote the "current week" slot, so the current week looked empty after reload.
4. Stop while browsing another week recorded time into that week; now always the current week. Timers crossing midnight/week boundary are split per day/week.
5. Blocks in week view: drag/resize/edit/delete used today's weekday instead of the block's day and ignored project number (could edit the wrong entry). Fixed; names with quotes/apostrophes/&/< no longer break the UI (HTML-escaped; copy uses data attributes).
6. Other tabs were closed/blanked (even with a running timer). Now a warning + cross-tab refresh; stable device id so a restored timer is still yours (Stop works offline).
7. Startup crashed where Notification is undefined (iPhone Safari tab); permission now requested on Start.
8. Double-clicking Start created duplicate timers; comment blur split the running entry when nothing changed; resume paths (table/PiP) never started sync/notifications/persistence and could start in the future.
9. Clear All left the all-weeks store + encrypted copy (data came back) and did not stop the running timer; now clears everything (and the cloud copy if connected).
10. Excel: all-weeks sheets ("Week YYYY-MM-DD") could not be re-imported; single-week export dropped clock times; tasks containing "Total" were skipped on import; numeric project numbers crashed the table; importing while viewing another week overwrote that week.
11. Missing alert styles (warning/danger), invisible Cancel button in mobile edit, delete button unreachable on touch, arrow keys changing week inside selects, idle reminder wiping other messages, week view rebuilt every second (broke clicks/drags), dead code throwing in editField.

## OneDrive sync hardening (feature unchanged)
- Merge of weeks was broken (JSON.parse on objects -> always "local wins"). Now newest-updatedAt per week, union otherwise; history merged instead of shallow-overwritten.
- Sync Now now pushes as well as pulls; uploads merge first so one device no longer overwrites another.
- Background sync/mirroring never opens a popup or redirects the page (mobile lost the page mid-timer); only Connect/Sync Now may.
- Another device's live timer is no longer wiped by unrelated saves; no toast every 5 s; conflict warning once.
- MSAL/XLSX load deferred and tolerant of being offline.

## Improvements
Undo for deleted entries/blocks; "All Day" fits hours to your data and a hint shows blocks outside visible hours; today highlight only in the current week; phone layout fixes (connection badge, safe-area).

## Known/not changed
Local encryption key is stored beside the data (obfuscation only). Concurrent offline edits to the same week on two devices: newest save wins for that week.

## Added: personal sync without OneDrive/Arcadis (no sign-in, no server)
- **Link Sync File** (Chrome/Edge desktop, Android Chrome): pick/create `timecard-tracker-sync.json` in any folder your own cloud app syncs (personal OneDrive, Dropbox, iCloud Drive, Google Drive, Syncthing, USB). The app merges with the same logic as OneDrive sync and writes back after every save (2 s debounce), on focus/visibility and every 2 min. The file handle is kept in IndexedDB; the browser may ask once per session ("Sync File Now" re-grants).
- **Export Sync File / Merge Sync File**: manual route that works in every browser (incl. iPhone Safari/Firefox).
- Safety: invalid JSON, foreign JSON or conflicted copies are never overwritten; unchanged data is not rewritten; running timers are not mirrored through the file.
- Can be used together with OneDrive sync (changes merged from one path are pushed to the other).

## Added: live timer shared through the sync file (start/stop on all linked devices)
- How devices "talk": they don't. Each device reads/writes its local copy of the sync file; your own sync app (OneDrive/Dropbox/Syncthing/...) copies it between devices. Delay = that app's delivery time.
- The file carries a `sharedTimer` record (id, running/stopped, start time, project/task/comment). Start writes it immediately; other devices notice the file change (3 s poll of the file's modified time), adopt the running timer and show it. Stop on ANY device records the entry once and writes "stopped"; the others merge the entry and clear their timer without recording again.
- Start-time edits are shared; a 60 s heartbeat marks the timer alive; a running record silent for >10 min is treated as abandoned and not adopted; a stopped timer can never be revived by an old copy of the file.
- Both devices starting different timers inside the sync delay -> conflict warning (nothing is merged or lost; stop one).
- Guard added: starting a timer while the comment dialog is open no longer creates a second timer if another device's timer was adopted meanwhile.
- Not available where the browser cannot link a file (iPhone Safari, Firefox). Tests: tools/timecard-tracker/test_livetimer.py (two isolated browser profiles sharing one file with a simulated 1 s sync delay).

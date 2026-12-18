Playwright regression tests (Chromium). They serve ../../projects/timecard-tracker/src as 'site' and stub the CDN scripts.
Copy src/* into a folder named `site` next to the scripts, then: python test_core.py && python test_sync.py && python test_filesync.py && python test_livetimer.py
(test_sync.py mocks MSAL + Microsoft Graph; no real sign-in.)

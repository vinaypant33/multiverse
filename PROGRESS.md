# Progress

**Current state:** Part 2 built and tested, awaiting review before Part 3.

| Part | Status |
|---|---|
| 1. Architecture | Approved 2026-12-23 ([document](docs/ARCHITECTURE.md)) |
| 2. Browser connection and profiles | Built, awaiting review |
| 3. Small tools | Not started |
| 4. Vision fallback | Not started |
| 5. Natural language agent | Not started |
| 6. Voice control | Not started |
| 7. Desktop app and Worktown | Not started |
| 8. Learning system | Not started |

## Decisions
- Private GitHub repository, `main` branch. Parts are built in order, with a review after each.
- User data in `%USERPROFILE%\.multiverse\`, outside the repository.
- One Qwen3-VL-8B for both agent and vision; voice models on CPU.
- Python 3.12 for development; the code targets 3.11 and later.
- Stop words are heard while a task is running, even with push-to-talk.
- Training targets the 4B model on this PC, if a trial shows it fits.
- The browser's publisher and product name are checked, because another browser is registered as `chrome.exe` on this PC.
- Profiles are locked by the operating system, so a crash never leaves one stuck.
- Deleting a profile is permanent and requires `confirm=True`.
- Only `http://` and `https://` addresses can be opened.

## Part 2 tests (2026-12-23, Python 3.12, Chrome 159, Edge 159)
- 49 unit tests and 8 real-browser tests pass.
- The demo opened two profiles on https://example.com in Chrome (visible) and Edge (hidden).
- Problems found by testing and fixed: a timed-out page blocked its tab; deleting a profile straight after closing it could fail.

## Known limits
- Not run on Python 3.11, which is not installed here; only the syntax was checked.
- While a profile is open, other programs on this PC could connect to its local control port.
- If the Python program is killed, its browser window stays open. Close that window before opening the profile again.
- LM Studio hung when loading the model on first request; explicit loading worked (relevant to Part 4).

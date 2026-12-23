# Progress

**Current state:** Part 3 built and tested, awaiting review before Part 4.

| Part | Status |
|---|---|
| 1. Architecture | Approved 2026-12-23 ([document](docs/ARCHITECTURE.md)) |
| 2. Browser connection and profiles | Done |
| 3. Small tools | Built, awaiting review |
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
- Element IDs are never reused. An ID is refused if its element has gone or its name has changed, even while the user is deciding.
- Approval rules are ordinary code covering English, Hindi and Hinglish. Anything unclear, such as a button without a name, asks. No answer within 2 minutes means no.
- Password, one-time code, PIN and card fields are never read, typed into or shown in screenshots. The user fills them in.
- Page alerts are closed automatically and reported. Page questions (OK/Cancel) go to the user.
- A click that arrives but changes nothing visible counts as success with an empty `effects` list, so that nothing is clicked twice by mistake.
- Pillow was added in Part 3 instead of Part 4, to mask screenshots.

## Part 2 tests (2026-12-23, Python 3.12, Chrome 159, Edge 159)
- 49 unit tests and 8 real-browser tests pass.
- The demo opened two profiles on https://example.com in Chrome (visible) and Edge (hidden).
- Problems found by testing and fixed: a timed-out page blocked its tab; deleting a profile straight after closing it could fail.

## Part 3 tests (2026-12-23)
- 124 tests pass in Chrome: 93 unit tests and 31 with a real browser. The 23 tool tests also pass in Edge.
- Problems found by testing and fixed: approval questions left out text fields; dropdown names included every option; `go_back` could report a failure although it worked; an Edge sign-in dialog was counted as a tab; a click could miss a button that was still moving.

## Known limits
- Private fields are recognised by type, label and name. A site that labels them unusually could be missed.
- CAPTCHAs are reported as `needs_user`, but recognition has not been tested against a real one.
- Risky words are only known in English, Hindi and Hinglish. Submit buttons ask in any language.
- Elements in closed shadow DOM and drawn on a canvas are not listed. The vision fallback in Part 4 covers them.
- With almost no free memory, browser screenshots can exceed their 30 second limit.
- Not run on Python 3.11, which is not installed here; only the syntax was checked.
- While a profile is open, other programs on this PC could connect to its local control port.
- If the Python program is killed, its browser window stays open. Close that window before opening the profile again.
- LM Studio hung when loading the model on first request; explicit loading worked (relevant to Part 4).

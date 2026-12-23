# Progress

**Current state:** Part 4 built and tested, awaiting review before Part 5.

| Part | Status |
|---|---|
| 1. Architecture | Approved 2026-12-23 ([document](docs/ARCHITECTURE.md)) |
| 2. Browser connection and profiles | Done |
| 3. Small tools | Done |
| 4. Vision fallback | Built, awaiting review |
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

## Part 4 tests (2026-12-23)
- Canvas task with Qwen3-VL-8B and the real mouse: completed, 3 of 3 targets found on the first attempt. 14 to 45 seconds per step while another program used the graphics card fully.
- Real clicks were exact on all four monitors, including one at 150% scaling and negative coordinates. Real typing (English, Hindi, emoji) and the stop hotkey work.
- 9 tests cover the fallback rules with a scripted model, without the real mouse.
- Found by testing and fixed: the model denied seeing targets without text until the question was reworded. The new wording was right in 8 of 8 trial questions, 3 of them about missing targets.
- **Not tested:** a person moving the mouse by hand to stop an action, and loading the model through Multiverse itself, because LM Studio already had it loaded.

Decisions:
- At most 3 attempts. An approved action is clicked once only. A known element must be hit exactly.
- Only a model on this computer is accepted. A model that was already loaded stays loaded.
- `click_by_description` was added as a 14th tool, because things drawn on a canvas have no element ID.
- The reason for each fallback is logged in `logs/fallbacks.jsonl`, without page text.

Real-mouse tests only run when asked for: set `MULTIVERSE_REAL_MOUSE=1`, and `MULTIVERSE_REAL_MODEL=1` for the model test.

## Known limits
- Private fields are recognised by type, label and name. A site that labels them unusually could be missed.
- CAPTCHAs are reported as `needs_user`, but recognition has not been tested against a real one.
- Risky words are only known in English, Hindi and Hinglish. Submit buttons ask in any language.
- Elements in closed shadow DOM and drawn on a canvas are not listed. `click_by_description` can click them, but typing into a canvas is not supported yet.
- With almost no free memory, browser screenshots can exceed their 30 second limit.
- Not run on Python 3.11, which is not installed here; only the syntax was checked.
- While a profile is open, other programs on this PC could connect to its local control port.
- If the Python program is killed, its browser window stays open. Close that window before opening the profile again.
- LM Studio hung when loading the model on first request; explicit loading worked (relevant to Part 4).
- Vision needs a visible browser window and about 6 GB of graphics memory. It is much slower while other programs use the graphics card.
- After a stop, `tools.stop.resume()` must be called before anything runs again.

# Progress

**Current state:** Parts 1 to 7 work. Part 8 collects examples and releases models safely; the training itself is still to be built.

| Part | Status |
|---|---|
| 1. Architecture | Done ([document](docs/ARCHITECTURE.md)) |
| 2. Browser connection and profiles | Done |
| 3. Small tools | Done |
| 4. Vision fallback | Done |
| 5. Natural language agent | Done |
| 6. Voice control | Built; **still to be tested with a real voice** |
| 7. Desktop app and Worktown | Done; Worktown itself is unchanged and needs the sample call added |
| 8. Learning system | A (collect) and D (safe release) done; B (imitation) and C (reinforcement) **not started** |

## Decisions
- The name is Webhand, because "multiverse" is already taken on PyPI. "webhand" was free there on 2026-12-24.
- GitHub repository, `main` branch. Parts are built in order, with a review after each.
- User data in `%USERPROFILE%\.webhand\`, outside the repository.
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

## Part 5 tests (2026-12-24)
Qwen3-VL-8B on local practice pages:

| Tasks | Passed | Steps | Fallback | Time per task |
|---|---|---|---|---|
| 20 sample tasks, used for tuning | 17 (85%) | 4.0 | 2 of 54 actions | 19.9 s |
| 8 new tasks | 6 (75%) | 3.9 | 0 of 22 | 18.7 s |
| 50 held-out tasks | 45 (90%) | 3.5 | 0 of 115 | 16.4 s |

- The 50 tasks first showed 40. In 5 of the 10 failures the result was right, but the check did not expect an approval question. The checks were corrected, and those 5 passed when run again. The step and time figures are from the first run.
- Earlier versions passed 12, 6 and 15 of the 20 tasks. Planning before each tool call and asking for proof of success helped most.
- After these 20 tasks, one line was changed: a click in a drawing now counts as a finished step. "Drawn page" has not been measured again with the real model.
- Known weak spots: comparing prices before acting; settings behind another tab; removing something can be done correctly but reported as "could not be confirmed"; it once guessed a first name from an email address (visible in the approval question).

## Part 6 tests (2026-12-24)
42 sentences (34 commands, 8 pieces of ordinary talk) through the real pipeline, spoken by **computer-made voices** with added noise:

| | Result |
|---|---|
| Right | 31 of 42 |
| Stop words | 5 of 5 |
| Requests understood completely | 11 of 16 (43 of 48 key words) |
| Clear yes recognised | **0 of 3** |
| Wrongly triggered actions | 0 |
| Recognition time | average 1.4 s; short words about 0.3 s |

- The computer voices mispronounce some short Hindi words, so these numbers may be too low or too high for a person. Record your own voice: `python -m tests.voice_benchmark --record`, then `--mine`.
- An unclear yes counts as no. Until yes is recognised reliably, use the button on the screen.
- Whole path tested with real models and a replaced microphone: a spoken question was answered correctly, and "Stop" ended a task about 2 s after the word began. The agent already holds still at the first sound.
- The real microphone opens and delivers sound. **Not tested:** a person speaking, the wake word, echo from loudspeakers, how the voices sound.

Decisions: two Whisper models, small for short sounds and turbo for sentences, both on the processor. Kokoro speaks both languages. Near misses are accepted for harmless words such as stop, never for yes.

## Part 7 tests (2026-12-24)
- 11 tests use the app's own buttons with a hidden browser and a scripted model. 9 more cover the service and the API.
- Tasks from the app and from another program both appear in History. The sample call ran as a separate program.
- Found by testing and fixed: approval questions were lost because of a name clash; stopping during a question was reported as "You said no"; port 8765 was already used on this PC, so the default is 18230.
- **Not tested:** the visible window by hand, a call from Worktown itself.

Decisions: PySide6. The API uses the standard library instead of FastAPI, needs a token and refuses requests from web pages. One task at a time. The model is unloaded after 5 idle minutes.

## Part 8 tests (2026-12-24)
- 12 tests: only judged tasks are stored, private data is masked, a demonstration is recorded like the agent's steps, passwords never appear, a model is replaced only if it is better.
- **Not tested:** comparing two real models; going back was tested with a scripted one.
- Stage B needs correct examples, which do not exist yet, a separate training environment (several GB) and a short trial with the 4B model on this graphics card. Stage C needs about 500 new examples after that.
- The 50 held-out tasks must never be used for tuning or training.

## Part 4 tests (2026-12-23)
- Canvas task with Qwen3-VL-8B and the real mouse: completed, 3 of 3 targets found on the first attempt. 14 to 45 seconds per step while another program used the graphics card fully.
- Real clicks were exact on all four monitors, including one at 150% scaling and negative coordinates. Real typing (English, Hindi, emoji) and the stop hotkey work.
- 9 tests cover the fallback rules with a scripted model, without the real mouse.
- Found by testing and fixed: the model denied seeing targets without text until the question was reworded. The new wording was right in 8 of 8 trial questions, 3 of them about missing targets.
- **Not tested:** loading the model through Webhand itself, because LM Studio already had it loaded.
- Run again on 2026-12-24 after the rename: the 4 real mouse and keyboard tests pass, with exact clicks on all four monitors. Several earlier attempts stopped with "You used the mouse" while the mouse was in use, as intended. The test with the real model was not run again, because another model filled the graphics memory.

Decisions:
- At most 3 attempts. An approved action is clicked once only. A known element must be hit exactly.
- Only a model on this computer is accepted. A model that was already loaded stays loaded.
- `click_by_description` was added as a 14th tool, because things drawn on a canvas have no element ID.
- The reason for each fallback is logged in `logs/fallbacks.jsonl`, without page text.

Real-mouse tests only run when asked for: set `WEBHAND_REAL_MOUSE=1`, and `WEBHAND_REAL_MODEL=1` for the model test.

## PyPI package (2026-12-24)
- Version 0.1.0 under the MIT licence is built and passes the PyPI check. It is **not uploaded yet**.
- Installed from the built file in a clean Python 3.12: the library, the command and the form demo work. The app and voice parts were checked with the packages already on this PC; a full new download of them was not tried.
- To build again: `python -m build`, then `python -m twine check dist/*`.

## Documentation (2026-12-24)
- `tests/integration/test_docs.py` runs every complete program in the README, the Python guide and the tutorial, compares the printed output, and checks the links between files. The agent programs use a scripted model there; the one in the tutorial was also run once with the real 8B model.

## Known limits
- Private fields are recognised by type, label and name. A site that labels them unusually could be missed.
- CAPTCHAs are reported as `needs_user`, but recognition has not been tested against a real one.
- Risky words are only known in English, Hindi and Hinglish. Submit buttons ask in any language.
- Elements in closed shadow DOM and drawn on a canvas are not listed. `click_by_description` can click them, but typing into a canvas is not supported yet.
- With almost no free memory, browser screenshots can exceed their 30 second limit.
- Not run on Python 3.11, which is not installed here; only the syntax was checked.
- While a profile is open, other programs on this PC could connect to its local control port.
- If the Python program is killed, its browser window stays open. Close that window before opening the profile again.
- Masking works by pattern. Names, addresses and other page text stay readable in the history and in examples.
- A demonstration does not record actions in frames from other sites.
- LM Studio hung when loading the model on first request, so Webhand loads it explicitly.
- Vision needs a visible browser window and about 6 GB of graphics memory. It is much slower while other programs use the graphics card.
- After a stop, `tools.stop.resume()` must be called before anything runs again.

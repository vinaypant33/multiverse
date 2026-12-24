# Multiverse architecture

Status: **approved 2026-12-23**. See [PROGRESS.md](../PROGRESS.md) for what is built.

## 1. Design in one paragraph

Every input (typed text, voice, Python, Worktown) becomes a call to one agent. The agent can only act through small tools. Every tool call passes one safety gate, then tries CDP (Method 1), checks the result, and falls back to vision plus real mouse and keyboard (Method 2) only when needed. The safety gate is ordinary code, not a model decision.

## 2. Data flow

```
 typed text   voice (Part 6)   Worktown API (Part 7)
      \            |            /
       +------> Agent loop <---+        observe -> pick one tool -> run -> verify
                   |
                   |        direct Python tool calls
                   v          |
              ToolRunner <----+         validates arguments, checks stop signal
                   |
              SafetyGate                asks the user before send/submit/buy/delete
                   |
         +---------+----------+
         v                    v
   Method 1: CDP        Method 2: vision
   JS snippets +        screenshot -> Qwen3-VL ->
   CDP input            real mouse/keyboard
         +---------+----------+
                   v
               Verifier                 did the expected change happen?
                   |
        ToolResult + History            success, method_used, result, error, duration
```

Example, "search for shoes":

1. The agent calls `read_page` and gets `[7] textbox "Search"`, `[8] button "Go"`.
2. The model picks `type_text(7, "shoes")`. The gate sees an ordinary text field and allows it.
3. CDP types the text. The verifier reads the field back.
4. The model picks `click(8)`. The gate recognises a search, not a purchase or message, and allows it.
5. The verifier sees the page change. The loop repeats until the goal is met or a limit is reached.

If a retry could repeat a side effect (for example, a click that may already have submitted a form), the runner does **not** fall back automatically. It re-reads the page first and asks the user if the outcome is unclear.

## 3. Folder structure

```
multiverse/
  pyproject.toml   README.md   PROGRESS.md
  docs/ARCHITECTURE.md
  src/multiverse/
    config.py  errors.py  privacy.py  preferences.py
    service.py   runs tasks for the app, voice and API     Part 7
    browser/     finder, launcher, cdp, session            Part 2
    profiles/    manager, lock                             Part 2
    tools/       base, runner, registry, one file per tool Part 3
    js/          prewritten .js snippets                   Part 3
    safety/      gate, stop, redact                        Part 3 onwards
    vision/      client, coordinates, capture, input       Part 4
    agent/       loop, prompt, limits                      Part 5
    voice/       listen, words, speak, assistant           Part 6
    history/     store                                     Part 7
    app/  api/                                             Part 7
    learning/    store, recorder, dataset, release         Part 8
    evaluation/  runner and the 50 held-out tasks          Part 8
    testsite/    local practice pages
  training/      later: separate environment, never imported by the app
  tests/         unit, integration, benchmark, voice_benchmark
  examples/
```

User data lives **outside the repository** in `%USERPROFILE%\.multiverse\` (profiles, history, settings, learning data). Login data therefore cannot be committed by accident; `.gitignore` is only a second layer.

## 4. Main classes

| Class | Responsibility |
|---|---|
| `BrowserFinder` | Find a genuine Chrome or Edge and check its publisher |
| `BrowserLauncher` | Start it, read `DevToolsActivePort`, shut it down cleanly |
| `CdpConnection` | One websocket: match IDs, route events, timeouts, disconnects |
| `BrowserSession` | Tabs, frames and lifecycle for one running profile |
| `ProfileManager` | Create, open, list, close, delete; one OS-level lock per profile |
| `Tool`, `ToolResult` | Typed arguments, JSON schema, the uniform result |
| `ToolRunner` | The only path to an action: gate, method choice, verification, log |
| `PageSnapshot` | Maps "12" to a real element; expires when the page changes |
| `SafetyGate` | Decides allow, ask or block; approval covers one exact action |
| `StopController` | One stop signal for hotkey, voice, UI and mouse movement |
| `VisionLocator`, `RealInput` | Find a target in a screenshot; operate the real mouse |
| `Agent` | The observe, choose, run, verify loop with limits |
| `HistoryStore` | Local SQLite plus a screenshot folder |

## 5. Dependencies

Added only when their part begins.

| Part | Package | Reason |
|---|---|---|
| 2 | `websockets` | Async CDP connection |
| 2 | `pytest`, `pytest-asyncio` | Tests |
| 3 | `pydantic` | Typed arguments, validation and JSON schemas from one definition |
| 4 | `httpx` | LM Studio and other OpenAI-compatible servers |
| 4 | `mss`, `Pillow` | Screen capture across monitors; crop and resize |
| 6 | `faster-whisper` | Local speech recognition, usable on CPU |
| 6 | `sounddevice` | Microphone access; Silero VAD, which detects the end of speech, comes with `faster-whisper` |
| 6 | Kokoro (`kokoro-onnx`) | Hindi and English speech |
| 7 | `PySide6` | The UI: native, one Python process, global hotkeys and tray |
| 7 | none | The token-protected API on 127.0.0.1 uses the standard library, not `fastapi` as first proposed |
| 8 | `torch`, `transformers`, `peft`, `trl`, `bitsandbytes` | Training only, in its own environment |

Mouse, keyboard, hotkey and DPI handling use the Windows API through the standard `ctypes` module. SQLite is also in the standard library.

Kokoro is Apache-2.0 and lists Hindi. Its usual phonemizer, espeak-ng, is GPL-3.0, which matters if the app is distributed. Many Piper voices have non-commercial terms. Part 6 will compare voices by ear and recheck licences.

## 6. What was measured on this computer (2026-12-23)

Ryzen AI 9 HX 370 (12 cores), 31 GB RAM, RTX 4060 Laptop with 8 GB VRAM, 4 monitors, Chrome 159, Edge 159.

| Check | Result |
|---|---|
| Qwen3-VL-8B Q4, 4096 context | Loads in 18 s; total VRAM in use reached **7.8 of 8.2 GB** |
| Tool calling | Correct (`click(12)`) in 3.1 s |
| Image plus strict JSON schema | Works |
| Coordinates | **Relative, 0-1000**, not pixels |
| Location error, 1920x1080 | 1 to 3 units, about 4 px, in 5.5 to 5.8 s |
| Location error, 1280x720 | 11 units vertically, about 8 px, in 3.2 s |
| LM Studio loading a model on first request | Hung until the 4-minute limit; explicit loading worked |

This was three simple images and one tool call: enough to fix the format, not to predict accuracy on real pages.

## 7. Biggest risks

| Risk | Handling |
|---|---|
| **8 GB VRAM is almost full with one model** | One Qwen3-VL serves both agent and vision. Whisper and speech run on CPU. Reduce LM Studio's parallel slots; test 8192 context before Part 5 |
| **Training Qwen3-VL-8B on 8 GB** | Not realistic; see section 8 |
| Wrong browser: on this PC the per-user Chrome registry entry points to **BrowserClaw** | Prefer the machine-wide entry; check publisher and product name |
| Debug port has no password: any program on this PC can control an open profile | 127.0.0.1 only, random port, never allow web origins, close when idle. Cannot be fully removed while using a port |
| Chrome 136+ ignores the debug port on the default profile | Already met by dedicated profiles |
| Page text tries to instruct the model | Marked as data; the gate is code, so a fooled model still cannot submit unapproved |
| Risky button not recognised (icon, unusual wording) | Rules use form type, element role and Hindi/English words; unclear cases ask |
| Elements change between reading and clicking | IDs belong to one snapshot; stale IDs are refused |
| Cross-origin iframes, popups, dialogs, closed shadow DOM | Attach to child targets over CDP; use vision for what remains |
| Vision clicks the wrong place | Per-monitor DPI awareness; capture only the browser window; check foreground window before clicking; 3 attempts at most |
| "Stop if the user moves the mouse" triggered by our own movement | Windows marks injected input; react only to physical movement |
| Sensitive data in screenshots | Mask known password and payment fields. Text drawn inside images cannot be reliably detected, so history is local and deletable |
| Sites forbid automation or show a CAPTCHA | Pause and hand over. No bypass or hiding |
| LM Studio load hang | Load explicitly with a time limit and show a clear error |

## 8. Hardware

Figures marked * are estimates, not measurements.

| Use | Minimum | Comfortable | This PC |
|---|---|---|---|
| Browser and tools | 8 GB RAM*, no GPU | 16 GB RAM* | Yes |
| Agent and vision, 8B | 8 GB VRAM, 16 GB RAM* | 12 GB VRAM* | Yes, tight |
| Voice alongside | 6 CPU cores* | 8+ cores* | Yes, on CPU |
| LoRA, Qwen3-VL-4B | 8 to 12 GB VRAM* | 16 GB* | Borderline, must be tested |
| LoRA, Qwen3-VL-8B | 16 GB VRAM* | 24 GB* | **No** |
| Reinforcement learning, 8B | 24 GB VRAM* | more | **No** |

For Part 8, the proposal is to train the **4B** model here if a short trial fits, or 8B on a larger GPU you control. Stages A and D work on this PC either way. Rented cloud GPUs would break the rule that data stays on your computer.

## 9. Places where the specification needs a choice

1. **Push-to-talk versus "ruko" at any time.** Stop words cannot be heard while the microphone is off. Proposal: while a task runs, the microphone listens for stop words only, with a visible indicator. The hotkey always works.
2. **Interrupting the app's voice on laptop speakers.** Without echo cancellation the app may hear itself. Proposal: full interruption with a headset; on speakers, only stop words and the hotkey interrupt.
3. **Hinglish accuracy.** No reliable benchmark was found. Part 6 will compare Whisper sizes on your own recordings.
4. **Python version.** Python 3.12 is installed alongside 3.10. The code targets 3.11 and later.

## 10. Sources

- [Chrome remote debugging changes](https://developer.chrome.com/blog/remote-debugging-port)
- [Qwen3-VL repository](https://github.com/QwenLM/Qwen3-VL)
- [Unsloth Qwen3-VL guide](https://unsloth.ai/docs/models/qwen3-vl-run-and-fine-tune)
- [LM Studio structured output](https://lmstudio.ai/docs/developer/openai-compat/structured-output)
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper)

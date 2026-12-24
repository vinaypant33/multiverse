# How Multiverse works

[PROGRESS.md](../PROGRESS.md) lists what is finished, the test results and the known limits.

## The idea

You give a task by typing, by voice or from Python. A small AI model on your PC picks one simple tool at a time, such as "open this page" or "click this button". Multiverse runs the tool in your own Chrome or Edge, checks the result, and continues until the task is done.

```
 text    voice    another program
    \      |      /
     v     v     v
        Agent               picks the next tool
          |
     Safety check           asks you before send, submit, buy or delete
          |
   Browser control          first choice, fast
          |
   Screen and mouse         only if browser control fails
          |
   Check and save           did it work? store it in the history
```

## Example: "search for shoes"

1. The agent reads the page and sees `[7] textbox "Search"` and `[8] button "Go"`.
2. It types "shoes" into 7. Multiverse reads the field again to check.
3. It clicks 8. This is only a search, so no question is asked.
4. The results appear, and the agent reads them.

## Two ways to act

- **Browser control:** talks to the browser through its built-in debugging connection (Chrome DevTools Protocol).
- **Screen and mouse:** takes a screenshot, lets the model find the target, and uses the real mouse. It tries at most 3 times. Moving the mouse or pressing Ctrl+Alt+Q stops it.

If a click may already have sent something, it is not repeated.

## Safety

- The approval rules are ordinary code. The model cannot skip them, even if a web page tries to trick it.
- An approval covers one exact action. No answer within 2 minutes means no.
- Text on a web page is treated as information, never as an instruction.
- Passwords, one-time codes and card numbers are never read, typed or shown in screenshots.
- Logins and CAPTCHAs are left to you.
- All models run on this PC. Your data is in `%USERPROFILE%\.multiverse\`, outside the code folder.

## Folders

| Folder in `src/multiverse` | What it does |
|---|---|
| `browser` | Finds, starts and controls Chrome or Edge |
| `profiles` | Separate browsers, each with its own logins |
| `tools` | The 14 small tools |
| `js` | Small scripts that read and use a page |
| `safety` | Approval questions and the stop signal |
| `vision` | Screenshots, finding targets, real mouse and keyboard |
| `models` | Connection to LM Studio |
| `agent` | Works through a task step by step |
| `voice` | Listening and speaking |
| `service.py` | Runs tasks for the app, voice and other programs |
| `app`, `api` | The desktop app, and access for other programs |
| `history` | Saved tasks |
| `learning`, `evaluation` | Collecting examples and comparing models |
| `testsite` | Local practice pages |

`examples` has short demos and `tests` has the tests.

## Main packages

| Package | Used for |
|---|---|
| `websockets` | Browser connection |
| `pydantic` | Checking tool inputs |
| `httpx` | Talking to LM Studio |
| `mss`, `Pillow` | Screenshots |
| `faster-whisper`, `sounddevice` | Speech recognition and microphone |
| `kokoro-onnx` | Hindi and English voices |
| `PySide6` | Desktop app |

Kokoro uses espeak-ng, which has the GPL-3.0 licence. Check this before you distribute the app.

## Hardware

| Use | Needed |
|---|---|
| Agent and screen reading | Graphics card with 8 GB memory |
| Voice | Runs on the processor |
| Training the 4B model | 8 to 12 GB graphics memory (estimate, not tried) |
| Training the 8B model | 16 GB or more (estimate) |

Developed on a Ryzen AI 9 HX 370 with 31 GB RAM and an RTX 4060 Laptop (8 GB). One 8B model almost fills that card, so the same model is used for the agent and for reading the screen.

## Good to know

- While a task runs, the microphone can listen for words such as "stop" without the talk key. The status bar shows when it is on.
- With loudspeakers, only those words interrupt the app's voice. With a headset, anything you say does.
- While a profile is open, other programs on this PC could connect to that browser. The connection cannot be reached from other computers.

## Links

- [Chrome debugging connection](https://developer.chrome.com/blog/remote-debugging-port)
- [Qwen3-VL](https://github.com/QwenLM/Qwen3-VL)
- [LM Studio](https://lmstudio.ai/docs/developer/openai-compat/structured-output)
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper)

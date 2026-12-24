# Desktop app and voice

Turn on the LM Studio server, then start the app:

```powershell
.venv\Scripts\webhand-app
```

![The history page](images/history.png)

| Screen | What it does |
|---|---|
| Agent | Start, pause and stop a task; answer approval questions |
| Voice | Turn voice on, correct what was understood |
| History | Every task from the app, voice and other programs |
| Profiles | Separate browsers with their own logins |
| Learning | Examples, demonstrations, and testing a new model |
| Settings | Model, limits, hotkeys, voice, access for other programs |

Press **Ctrl+Alt+Q** in any program to stop everything. When Webhand uses the real mouse, moving the mouse stops it too.

## Voice

Download the speech models once (about 2.5 GB). After that voice works without the internet:

```powershell
.venv\Scripts\python -m webhand.voice.models small turbo
```

Turn voice on in the app, press **Ctrl+Alt+Space** in any program, and speak English, Hindi or Hinglish. The text is shown for 3 seconds so that you can correct it.

During a spoken task these words work at once, without the language model:

| | English | Hindi |
|---|---|---|
| Stop | stop | रुको, रुक जाओ, बस करो |
| Pause, continue | pause, continue | एक मिनट, आगे बढ़ो |
| Back, repeat | go back, repeat that | वापस जाओ, फिर से बोलो |

Before anything is sent, bought or deleted, the details are read out and only a clear yes counts. If it does not understand your yes, use the button on the screen. Never say passwords. The status bar shows when the microphone is on.

To measure how well it understands you, record the test sentences in your own voice. This needs the code from GitHub, and the recordings stay on your PC:

```powershell
.venv\Scripts\python -m tests.voice_benchmark --record
.venv\Scripts\python -m tests.voice_benchmark --mine
```

## Learning

Learning is off until you turn it on. Then each task ends with "Was this correct?", and nothing is stored before you answer. You can also record how you do a task yourself. Examples can be viewed, deleted and exported as training data.

A new model is used only if it passes more of 50 fixed tasks than the current one and does nothing without asking. One click goes back. Training itself is not included yet.

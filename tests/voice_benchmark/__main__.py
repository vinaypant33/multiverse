"""Measure speech recognition through the real pipeline.

    python -m tests.voice_benchmark --record     read the sentences aloud once
    python -m tests.voice_benchmark --mine       measure with your recordings
    python -m tests.voice_benchmark              measure with computer-made voices

Computer voices mispronounce some short Hindi words, so only your own recordings
show how well Multiverse understands you. They stay in its data folder.
"""

import argparse
import asyncio
import sys
from dataclasses import replace

import numpy as np

from multiverse.config import data_dir
from multiverse.voice import listen
from multiverse.voice.listen import BLOCK, RATE, Listener, Recogniser, SpeechDetector
from multiverse.voice.settings import VoiceSettings
from multiverse.voice.speak import Speaker
from multiverse.voice.words import control_word, is_hindi, normal, yes_or_no

from .commands import CHAT, COMMANDS

VOICES = {True: ("hm_omega", "hm_psi"),
          False: ("af_heart", "bm_george", "am_michael", "bf_emma")}


class Tape:
    def __init__(self, sound):
        self.sound, self.place = sound, 0

    async def read(self):
        block = self.sound[self.place : self.place + BLOCK]
        self.place += BLOCK
        return np.pad(block, (0, BLOCK - len(block)))


def record(speaker, spoken, number, noise, random):
    hindi = is_hindi(spoken.text)
    names = VOICES[hindi]
    sound, rate = speaker._kokoro.create(
        spoken.text, voice=names[number % len(names)], speed=1.0, lang="hi" if hindi else "en-us"
    )
    places = np.arange(0, len(sound), rate / RATE)
    sound = np.interp(places, np.arange(len(sound)), sound).astype(np.float32)
    quiet = np.zeros(RATE // 2, np.float32)
    sound = np.concatenate([quiet, sound * 0.5, np.zeros(RATE * 2, np.float32)])
    return (sound + random.normal(0, noise, len(sound))).astype(np.float32)


def own_file(number):
    return data_dir() / "voice_test" / f"{number:02}.npy"


async def record_all(settings):
    own_file(0).parent.mkdir(parents=True, exist_ok=True)
    print("Read each sentence aloud. Press Enter first, then speak. Ctrl+C ends.")
    for number, spoken in enumerate([*COMMANDS, *CHAT]):
        await asyncio.to_thread(input, f"\n{number + 1}. {spoken.text}   [Enter] ")
        microphone = listen.Microphone()
        microphone.open()
        try:
            sound = await Listener(microphone, SpeechDetector(), settings).sentence(8)
        finally:
            microphone.close()
        if sound is None:
            print("Nothing was heard, so this one is skipped.")
        else:
            np.save(own_file(number), np.concatenate([sound, np.zeros(RATE * 2, np.float32)]))


def understood(text):
    word, answer = control_word(text), yes_or_no(text)
    return word or {True: "yes", False: "no", None: "task"}[answer]


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--size", default="turbo")
    parser.add_argument("--window", type=float)
    parser.add_argument("--noise", type=float, default=0.01)
    parser.add_argument("--part", default="1/1")
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--record", action="store_true")
    parser.add_argument("--mine", action="store_true")
    options = parser.parse_args()
    settings = replace(VoiceSettings(), size=options.size, threads=options.threads)
    if options.record:
        return await record_all(settings)
    if options.window:
        listen._LONG_WINDOW = options.window
    ears, speaker = Recogniser(settings), Speaker(settings)
    part, parts = map(int, options.part.split("/"))
    random = np.random.default_rng(1)
    right, wrong, times, words, found = 0, 0, [], 0, 0
    chosen = list(enumerate([*COMMANDS, *CHAT]))[part - 1 :: parts]
    for number, spoken in chosen:
        if options.mine and not own_file(number).is_file():
            continue
        sound = np.load(own_file(number)) if options.mine else record(speaker, spoken, number, options.noise, random)
        quick = 0.4 if spoken.kind in ("stop", "pause", "continue", "back", "repeat") else None
        listener = Listener(Tape(sound), SpeechDetector(), settings)
        audio = await listener.sentence(5, lambda silence=quick: silence)
        heard = await ears.recognise(audio) if audio is not None else None
        text = heard.text if heard else ""
        kind = understood(text)
        if spoken.kind == "chat":
            good = kind == "task"  # not a control word and not an answer
        elif spoken.kind == "task":
            plain = normal(text)
            hits = [any(normal(form) in plain for form in group) for group in spoken.needs]
            words, found = words + len(hits), found + sum(hits)
            good = kind == "task" and all(hits)
        else:
            good = kind == spoken.kind
        if not good and kind != "task":
            wrong += 1  # something would have been triggered that nobody asked for
        right += good
        if heard:
            times.append(heard.seconds)
        print(f"{'PASS' if good else 'FAIL'}  {spoken.kind:<9}{spoken.text}  ->  {text}"
              f"  [{len(audio) / RATE if heard else 0:.1f} s sound, {heard.seconds if heard else 0} s]", flush=True)
    if not times:
        sys.exit("There are no recordings. Run with --record first.")
    print(f"\nModel {options.size}, noise {options.noise}")
    print(f"Right             {right}/{len(times)}")
    print(f"Key words heard   {found}/{words}")
    print(f"Wrongly triggered {wrong}")
    print(f"Recognition time  average {np.mean(times):.2f} s, longest {max(times):.2f} s")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())

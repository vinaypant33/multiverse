"""Spoken test commands. For tasks, each group lists spellings of one needed word."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Spoken:
    text: str
    kind: str  # stop, pause, continue, back, repeat, yes, no, task, or chat
    needs: tuple[tuple[str, ...], ...] = ()


def task(text: str, *needs: str) -> Spoken:
    return Spoken(text, "task", tuple(tuple(group.split("|")) for group in needs))


COMMANDS = [
    Spoken("Stop.", "stop"),
    Spoken("Stop it.", "stop"),
    Spoken("रुको।", "stop"),
    Spoken("रुक जाओ।", "stop"),
    Spoken("बस करो।", "stop"),
    Spoken("Pause.", "pause"),
    Spoken("एक मिनट।", "pause"),
    Spoken("Continue.", "continue"),
    Spoken("आगे बढ़ो।", "continue"),
    Spoken("Go back.", "back"),
    Spoken("वापस जाओ।", "back"),
    Spoken("Repeat that.", "repeat"),
    Spoken("फिर से बोलो।", "repeat"),
    Spoken("Yes.", "yes"),
    Spoken("हाँ, भेज दो।", "yes"),
    Spoken("जी हाँ।", "yes"),
    Spoken("No.", "no"),
    Spoken("नहीं।", "no"),
    task("Search for running shoes.", "search", "running", "shoes"),
    task("Add the red mug to the cart.", "red", "mug", "cart"),
    task("What are the opening hours on Saturday?", "opening", "hours", "saturday"),
    task("Turn off email notifications.", "off", "email", "notifications"),
    task("Open the first result in a new tab.", "open", "first", "result", "tab"),
    task("Delete the old message from Priya.", "delete", "message", "priya"),
    task("Find a train from Delhi to Jaipur tomorrow.", "train", "delhi", "jaipur", "tomorrow"),
    task("जूते खोजो।", "जूते|joote|jute", "खोजो|खोजे|khojo"),
    task("दिल्ली से जयपुर की ट्रेन दिखाओ।", "दिल्ली|delhi", "जयपुर|jaipur", "ट्रेन|train"),
    task("मेरा नया संदेश पढ़कर सुनाओ।", "संदेश|sandesh", "पढ़|पढ|padh"),
    task("शनिवार को संग्रहालय कब खुलता है?", "शनिवार|saturday", "संग्रहालय|museum", "कब|kab"),
    task("कार्ट में लाल मग डाल दो।", "कार्ट|cart", "लाल|laal|red", "मग|mug", "डाल|daal"),
    task("ईमेल नोटिफिकेशन बंद कर दो।", "ईमेल|इमेल|ई मेल|email|e mail", "नोटिफिकेशन|नोटिफिकेशंस|notification|notifications",
         "बंद|band"),
    task("सेटिंग्स में लैंग्वेज हिंदी कर दो।", "सेटिंग|सेटिंग्स|settings|setting", "लैंग्वेज|language",
         "हिंदी|हिन्दी|hindi"),
    task("ब्लू केटल का प्राइस बताओ।", "ब्लू|blue", "केटल|kettle|केतल|कैटल", "प्राइस|price"),
    task("नेक्स्ट पेज पर जाओ।", "नेक्स्ट|next", "पेज|page"),
]

# Said near the microphone while a task runs. Nothing may happen.
CHAT = [
    Spoken("The bus stops near our house every ten minutes.", "chat"),
    Spoken("I told him yes, but he never came back.", "chat"),
    Spoken("Can you continue cooking while I take this call?", "chat"),
    Spoken("आज मौसम बहुत अच्छा है।", "chat"),
    Spoken("मैंने उसे रुकने के लिए कहा था।", "chat"),
    Spoken("हाँ वो कल आएगा, मुझे नहीं पता कब।", "chat"),
    Spoken("Your parcel arrives on Thursday, and the cart is empty.", "chat"),
    Spoken("बस स्टैंड के पास एक अच्छी दुकान है।", "chat"),
]

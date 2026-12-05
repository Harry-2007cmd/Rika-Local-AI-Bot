"""Long-term memory: the things you ask Rika to remember, kept between sessions.

Rika saves only what you explicitly tell her to ("remember that ..."). It stays
on this PC in data/memory.json, which is never uploaded to GitHub."""
import datetime
import json
import os
import re

import config

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "memory.json")

_LEAD = r"^\W*(?:(?:hey|ok|okay)\s+)?(?:rika\b[,\s]*)?(?:(?P<polite>(?:can|could|would|will) you)\s+)?(?:please\s+)?"
_REMEMBER = re.compile(_LEAD + r"(?:/remember|remember|make a note|note down)\b[,:]?\s*(?P<that>that\b\s*)?(?P<rest>.*)$",
                       re.I | re.S)
_FORGET = re.compile(_LEAD + r"(?:/forget|forget)\b[,:]?\s*(?P<rest>.*)$", re.I | re.S)
_SHOW = re.compile(_LEAD + r"(?:/memory|what do you (?:remember|know)(?: about me)?|(?:show|list)(?: me)?(?: your| my)? "
                   r"(?:memory|memories)|what have you remembered)\W*$", re.I)
_WIPE = re.compile(_LEAD + r"(?:/forget all|(?:clear|erase|delete|wipe)(?: all)?(?: your| my)? (?:memory|memories)|"
                   r"forget (?:all (?:your |my )?memories|everything (?:you remember|about me)))\W*$", re.I)
# secrets are refused: the memory file is plain text
_SECRET = re.compile(r"\b(?:password|passcode|pass ?word|pin|otp|cvv|api key|secret key|private key)\b|"
                     r"\b(?:\d[ -]?){12,19}\b", re.I)
_NUMBERS = {w: n for n, w in enumerate("one two three four five six seven eight nine ten".split(), 1)}
_STOP = set("a an and are am about be can do does for have how i in is it me my of on or please rika tell that the "
            "this to was what when where which who why you your".split())


def _words(text):
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _STOP}


class Memory:
    def __init__(self, path=PATH):
        self.path = path
        self.items = []             # {"text", "added"}
        self.broken = False         # file exists but cannot be read: never overwrite it
        try:
            with open(path, encoding="utf-8") as f:
                self.items = [i for i in json.load(f) if isinstance(i.get("text"), str)]
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, AttributeError):
            self.broken = True

    def _save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        temp = self.path + ".tmp"
        with open(temp, "w", encoding="utf-8") as f:
            json.dump(self.items, f, indent=1, ensure_ascii=False)
        os.replace(temp, self.path)

    def texts(self):
        return [i["text"] for i in self.items]

    def add(self, text):
        """Save a fact; returns what Rika should say."""
        text = " ".join(text.split()).strip(" .!")
        if self.broken:
            return f"I can't read my memory file ({self.path}), so I haven't changed it."
        if _SECRET.search(text):
            return "I won't save passwords, PINs or card numbers."
        if len(text) > config.MEMORY_MAX_CHARS:
            return "That is too long to remember. Please say it in a shorter way."
        if text.lower() in (t.lower() for t in self.texts()):
            return "I already remember that."
        if len(self.items) >= config.MEMORY_MAX_ITEMS:
            return "My memory is full. Ask me to forget something first."
        self.items.append({"text": text, "added": f"{datetime.date.today():%Y-%m-%d}"})
        self._save()
        return f"I'll remember that: {text}."

    def find(self, what):
        """Positions of the facts that `what` refers to: a list number, or matching words."""
        what = what.lower().strip(" .!?")
        number = re.fullmatch(r"(?:(?:memory|number|item)\s+)*(\d+|" + "|".join(_NUMBERS) + ")", what)
        if number:
            n = _NUMBERS.get(number.group(1)) or int(number.group(1))
            return [n - 1] if 0 < n <= len(self.items) else []
        wanted = _words(what)
        if not wanted:
            return []
        share = [len(wanted & _words(t)) / len(wanted) for t in self.texts()]
        best = max(share, default=0)
        return [i for i, s in enumerate(share) if s == best and s >= 0.6]

    def remove(self, position):
        text = self.items.pop(position)["text"]
        self._save()
        return text

    def clear(self):
        self.items = []
        self._save()

    def listing(self):
        if not self.items:
            return "I have nothing saved yet. Say: remember that, followed by the fact."
        return "Here is what I remember:\n" + "\n".join(f"  {n}. {t}" for n, t in enumerate(self.texts(), 1))

    def covers(self, question):
        """Is this a question about the user that a saved fact speaks to?"""
        if not re.search(r"\b(?:my|i|me)\b", question, re.I):
            return False
        wanted = _words(question)
        return bool(wanted) and any(len(wanted & _words(t)) / len(wanted) >= 0.5 for t in self.texts())

    def handle(self, message, confirm=None):
        """If the message is a memory command, carry it out and return the reply; else None."""
        text = " ".join(message.split())
        if _SHOW.match(text):
            return self.listing()
        if _WIPE.match(text):
            if self.broken:
                return f"I can't read my memory file ({self.path}), so I haven't changed it."
            if not self.items:
                return "There is nothing to forget."
            if confirm is None or not confirm(f"Erase everything I remember ({len(self.items)} saved)?"):
                return "Okay, I kept them."
            self.clear()
            return "All memories erased."
        m = _REMEMBER.match(text)
        if m:
            rest = m.group("rest").strip()
            typed = text.startswith("/")
            if not typed:
                # questions such as "remember when ...?" or "can you remember things?" are chat
                if re.match(r"(?:when|what|if|how|who|where|why|me\b)", rest, re.I) or len(rest.split()) < 2:
                    return None
                if m.group("polite") and not (m.group("that") or re.match(r"(?:my|i)\b", rest, re.I)):
                    return None
            return self.add(rest) if rest.strip(" .") else "Tell me what to remember, for example: /remember I like tea"
        m = _FORGET.match(text)
        if m:
            rest = re.sub(r"^(?:that|about)\b\s*", "", m.group("rest").strip(), flags=re.I)
            found = self.find(rest)
            typed = text.startswith("/")
            if len(found) == 1:
                return f"Forgotten: {self.remove(found[0])}."
            if found:
                return "That matches more than one. Say forget and the number.\n" + self.listing()
            if typed or re.match(r"(?:my|number|memory)\b", rest, re.I):
                return "I have nothing saved that matches. " + self.listing()
        return None

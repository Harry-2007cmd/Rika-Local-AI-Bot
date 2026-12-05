"""What Rika is allowed to do, and asking you first when you have not decided.

Two capabilities need permission: going online ("web") and using your files
("documents"). Each is "allow", "ask" or "deny". Your lasting answers are saved
in data/permissions.json; anything unclear counts as "no"."""
import json
import os
import re

import config

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "permissions.json")
LEVELS = ("allow", "ask", "deny")
NAMES = {"web": "web search", "documents": "your documents"}


def parse_answer(text):
    """Turn a typed or spoken answer into "yes", "always", "no", "never" or None."""
    t = (text or "").lower().replace("'", "").replace("’", "")
    words = set(re.findall(r"[a-z]+", t))
    if "never" in words:
        return "never"
    if words & {"no", "n", "nope", "dont", "not", "deny", "stop", "cancel"}:
        return "no"
    if words & {"always", "a"} and len(words) <= 3:
        return "always"
    if words & {"yes", "y", "yeah", "yep", "sure", "ok", "okay", "allow", "once"}:
        return "yes"
    return None


class Permissions:
    def __init__(self, path=PATH, asker=None):
        self.path = path
        self.asker = asker          # function(question) -> the person's answer as text
        self.saved = {}
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            self.saved = {k: v for k, v in data.items() if k in NAMES and v in LEVELS}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError):
            # a damaged file must never widen access: fall back to asking
            self.saved = {k: "ask" for k in NAMES}

    def level(self, name):
        level = self.saved.get(name, config.PERMISSION_DEFAULTS.get(name, "ask"))
        return level if level in LEVELS else "ask"

    def set(self, name, level):
        self.saved[name] = level
        self._save()

    def reset(self):
        self.saved = {}
        self._save()

    def _save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.saved, f)

    def request(self, name, question):
        """True if Rika may do this now. Asks the person when the level is "ask"."""
        level = self.level(name)
        if level != "ask":
            return level == "allow"
        if self.asker is None:
            return False
        answer = parse_answer(self.asker(f"{question} (yes / no / always / never)"))
        if answer == "always":
            self.set(name, "allow")
        elif answer == "never":
            self.set(name, "deny")
        return answer in ("yes", "always")

    def summary(self):
        words = {"allow": "allowed", "ask": "ask first", "deny": "blocked"}
        return ". ".join(f"{NAMES[n].capitalize()}: {words[self.level(n)]}" for n in NAMES) + "."

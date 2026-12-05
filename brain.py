"""Talks to the model. Yields only the final answer as it streams in."""
import datetime

import ollama

import config

OPEN_TAG, CLOSE_TAG = "<think>", "</think>"


class ThinkStripper:
    """Removes <think>...</think> blocks from a stream, even when a tag is
    split across chunks."""

    def __init__(self):
        self.buf = ""
        self.inside = False
        self.started = False  # has any visible text been emitted yet?

    def feed(self, text):
        self.buf += text
        out = []
        while True:
            if self.inside:
                i = self.buf.find(CLOSE_TAG)
                if i == -1:
                    keep = len(CLOSE_TAG) - 1
                    self.buf = self.buf[-keep:]
                    break
                self.buf = self.buf[i + len(CLOSE_TAG):]
                self.inside = False
            else:
                i = self.buf.find(OPEN_TAG)
                if i == -1:
                    # hold back a possible partial "<think" at the end
                    hold = 0
                    for k in range(min(len(OPEN_TAG) - 1, len(self.buf)), 0, -1):
                        if OPEN_TAG.startswith(self.buf[-k:]):
                            hold = k
                            break
                    out.append(self.buf[: len(self.buf) - hold])
                    self.buf = self.buf[len(self.buf) - hold:]
                    break
                out.append(self.buf[:i])
                self.buf = self.buf[i + len(OPEN_TAG):]
                self.inside = True
        return self._tidy("".join(out))

    def flush(self):
        rest = "" if self.inside else self.buf
        self.buf = ""
        return self._tidy(rest)

    def _tidy(self, text):
        # drop blank space left where the thinking block was, at the very start
        if not self.started:
            text = text.lstrip()
            if text:
                self.started = True
        return text


def build_messages(history, context=None, facts=()):
    recent = [dict(m) for m in history[-config.MAX_HISTORY_MESSAGES:]]
    if context and recent:
        # put what was found right before the question it belongs to
        recent.insert(len(recent) - 1, {"role": "system", "content": context})
    system = f"{config.SYSTEM_PROMPT} Today is {datetime.datetime.now():%A %d %B %Y, %H:%M}."
    if facts:
        system += ("\nThe user asked you to remember these facts (in their own words, so 'I' and 'my' mean "
                   "the user). Use them when relevant:\n" + "\n".join(f"- {f}" for f in facts))
    return [{"role": "system", "content": system}] + recent


def stream_chunks(client, history, thinking, context=None, facts=()):
    """Stream Rika's reply: yields the visible text only."""
    stream = client.chat(
        model=config.MODEL,
        messages=build_messages(history, context, facts),
        stream=True,
        think=thinking,
        keep_alive=config.KEEP_ALIVE,
        options={"temperature": config.TEMPERATURE, "num_ctx": config.CONTEXT_WINDOW},
    )
    stripper = ThinkStripper()
    separated = False            # Ollama delivered the reasoning in its own field
    pending, released = "", not thinking
    for chunk in stream:
        msg = chunk["message"]
        if msg.get("thinking"):
            separated = True
        text = msg["content"]
        if not text:
            continue
        if not released and not separated:
            # Thinking mode, reasoning mixed into the text and possibly missing its
            # opening tag: hold everything back until the closing tag shows up.
            pending += text
            if CLOSE_TAG not in pending:
                continue
            text, pending, released = pending.split(CLOSE_TAG, 1)[1], "", True
        visible = stripper.feed(text)
        if visible:
            yield visible
    if pending:                  # the model never used think tags: show what it said
        shown = stripper.feed(pending)
        if shown:
            yield shown
    tail = stripper.flush()
    if tail:
        yield tail


def make_client():
    return ollama.Client(host=config.OLLAMA_HOST)

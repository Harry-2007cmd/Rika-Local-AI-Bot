"""Talks to the model. Yields only the final answer as it streams in."""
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


def build_messages(history, context=None, use_web=False):
    recent = [dict(m) for m in history[-config.MAX_HISTORY_MESSAGES:]]
    if context and recent:
        # put document excerpts right before the question they belong to
        recent.insert(len(recent) - 1, {"role": "system", "content": context})
    system = config.SYSTEM_PROMPT
    if use_web:
        import websearch

        system += websearch.WEB_HINT
    return [{"role": "system", "content": system}] + recent


def _stream_once(client, messages, thinking, tools, calls):
    """Stream one model turn: yields visible text; tool calls the model makes go into `calls`."""
    kwargs = dict(
        model=config.MODEL,
        messages=messages,
        stream=True,
        think=thinking,
        options={"temperature": config.TEMPERATURE, "num_ctx": config.CONTEXT_WINDOW},
    )
    if tools:
        kwargs["tools"] = tools
    stream = client.chat(**kwargs)
    stripper = ThinkStripper()
    separated = False            # Ollama delivered the reasoning in its own field
    pending, released = "", not thinking
    for chunk in stream:
        msg = chunk["message"]
        if msg.get("thinking"):
            separated = True
        calls.extend(msg.get("tool_calls") or [])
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
    if pending and not calls:    # the model never used think tags: show what it said
        shown = stripper.feed(pending)
        if shown:
            yield shown
    tail = stripper.flush()
    if tail and not calls:
        yield tail


def stream_chunks(client, history, thinking, context=None, use_web=False, notify=print):
    """Stream Rika's reply. If web search is on and the model asks for it, run the search
    and let the model continue with the results."""
    messages = build_messages(history, context, use_web)
    tools = None
    if use_web:
        import websearch

        tools = [websearch.TOOL]
        # Obvious cases ("google ...", "latest news ...", weather) are searched right away,
        # because a small model does not always decide to call the search tool by itself.
        plan = websearch.plan_search(history[-1]["content"]) if history else None
        if plan:
            found = websearch.web_search(plan[0], plan[1], notify, client)
            messages.insert(len(messages) - 1, {"role": "system", "content": found})
            tools = None
    for turn in range(config.MAX_TOOL_ROUNDS + 1):
        calls = []
        last = turn == config.MAX_TOOL_ROUNDS      # no more searches after the last allowed round
        yield from _stream_once(client, messages, thinking, None if last else tools, calls)
        if not calls:
            return
        messages.append({"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": c["function"]["name"], "arguments": dict(c["function"]["arguments"] or {})}}
            for c in calls]})
        for c in calls:
            name, args = c["function"]["name"], dict(c["function"]["arguments"] or {})
            messages.append({"role": "tool", "tool_name": name,
                             "content": websearch.run_tool(name, args, notify, client)})


def make_client():
    return ollama.Client(host=config.OLLAMA_HOST)

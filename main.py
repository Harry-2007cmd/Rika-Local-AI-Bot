"""Rika - chat in the terminal, by text or by voice.

Commands: /voice  toggle voice input (speak instead of typing)
          In voice mode say "text mode" to go back to typing, "goodbye" to quit,
          "mute" / "unmute" to turn spoken replies off / on,
          "think mode on" / "think mode off" to switch thinking mode,
          "update documents" to rescan, "list documents" to hear what is indexed,
          "clear conversation" to reset, "documents on" / "documents off" to use them or not,
          "web on" / "web off" to allow or block web search, "test web search" to check it
          /mute   toggle spoken replies (separately for text mode and voice mode)
          /clear  reset the conversation
          /think  toggle Qwen3 thinking mode
          /index  scan the Documents folder (new or changed files only)
          /docs   list indexed documents;  /docs on | /docs off  use them or not
          /web on | /web off  allow or block web search (off = fully offline)
          /web test  check which search engines work
          /exit   quit
"""
import os
import re
import sys

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
# Keep downloaded speech models inside the project folder (D:) instead of C:\Users\...\.cache
os.environ.setdefault(
    "HF_HOME", os.path.join(os.path.dirname(os.path.abspath(__file__)), "models", "huggingface")
)

import brain
import config

SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")

# Things you can say in voice mode (matched against the whole sentence).
VOICE_OFF_PHRASES = {"text mode", "stop voice", "voice off", "exit voice mode", "stop listening"}
QUIT_PHRASES = {"exit", "quit", "goodbye", "bye", "good bye"}
MUTE_PHRASES = {"mute", "mute yourself", "be quiet", "stop talking", "stop speaking", "silent mode"}
UNMUTE_PHRASES = {"unmute", "un mute", "unmute yourself", "start talking", "start speaking", "speak again"}
THINK_ON_PHRASES = {"think mode on", "thinking mode on", "turn on think mode", "turn on thinking mode",
                    "think mode", "thinking mode", "start thinking", "think harder", "enable thinking"}
INDEX_PHRASES = {"update documents", "index documents", "scan documents", "update my documents",
                 "reload documents", "refresh documents"}
LIST_DOCS_PHRASES = {"list documents", "list my documents", "show documents", "what documents do you have",
                     "which documents do you have", "what files do you have"}
CLEAR_PHRASES = {"clear", "clear conversation", "clear chat", "clear history", "reset conversation",
                 "reset chat", "new conversation", "start over", "forget everything", "forget this conversation"}
WEB_ON_PHRASES = {"web on", "web search on", "internet on", "turn on web search", "turn on the internet",
                  "enable web search", "go online", "online mode"}
WEB_TEST_PHRASES = {"test web search", "test web", "test the web", "check web search", "web test", "test internet"}
WEB_OFF_PHRASES = {"web off", "web search off", "internet off", "turn off web search", "turn off the internet",
                   "disable web search", "go offline", "offline mode", "stop searching the web"}
DOCS_ON_PHRASES = {"documents on", "turn on documents", "use documents", "use my documents", "document search on",
                   "search documents", "enable documents", "start using documents"}
DOCS_OFF_PHRASES = {"documents off", "turn off documents", "stop using documents", "dont use documents",
                    "do not use documents", "document search off", "disable documents", "ignore documents"}
THINK_OFF_PHRASES = {"think mode off", "thinking mode off", "turn off think mode", "turn off thinking mode",
                     "stop thinking", "fast mode", "disable thinking"}


def spoken_command(text):
    """Return the command name for a transcribed sentence, or None."""
    t = re.sub(r"[^a-z ]", "", text.lower()).strip()
    if t in VOICE_OFF_PHRASES:
        return "text"
    if t in QUIT_PHRASES:
        return "quit"
    if t in MUTE_PHRASES:
        return "mute"
    if t in UNMUTE_PHRASES:
        return "unmute"
    if t in THINK_ON_PHRASES:
        return "think_on"
    if t in THINK_OFF_PHRASES:
        return "think_off"
    if t in INDEX_PHRASES:
        return "index"
    if t in LIST_DOCS_PHRASES:
        return "docs"
    if t in CLEAR_PHRASES:
        return "clear"
    if t in WEB_ON_PHRASES:
        return "web_on"
    if t in WEB_OFF_PHRASES:
        return "web_off"
    if t in WEB_TEST_PHRASES:
        return "web_test"
    if t in DOCS_ON_PHRASES:
        return "docs_on"
    if t in DOCS_OFF_PHRASES:
        return "docs_off"
    return None


def notice(message):
    """Show a status line (e.g. a web search) in place of the half-printed 'Rika:' prompt."""
    print("\r\033[K" + message, flush=True)
    print(f"{config.ASSISTANT_NAME}: ", end="", flush=True)


def reply(client, history, thinking, speaker, context=None, use_web=False):
    """Stream the reply to the screen and speak it sentence by sentence."""
    full, buffer = [], ""
    for text in brain.stream_chunks(client, history, thinking, context, use_web, notice):
        print(text, end="", flush=True)
        full.append(text)
        if speaker:
            buffer += text
            parts = SENTENCE_END.split(buffer)
            for sentence in parts[:-1]:
                speaker.say(sentence)
            buffer = parts[-1]
    print()
    if speaker:
        speaker.say(buffer)
        speaker.wait()
    return "".join(full)


def load_speaker():
    try:
        from tts import Speaker

        return Speaker()
    except Exception as err:
        print(f"(voice output unavailable: {err})")
        return None


def load_listener():
    try:
        from audio_io import Listener

        return Listener()
    except Exception as err:
        print(f"(voice input unavailable: {err})")
        return None


def load_documents(client):
    try:
        import docs

        return docs.DocumentIndex(client)
    except Exception as err:
        print(f"(document search unavailable: {err})")
        return None


def run_index(index):
    """Manual scan (/index): retries every file, including ones skipped before."""
    if index is None:
        return
    print("(scanning documents ...)")
    try:
        index.unreadable = {}
        index.update()
        if config.AUTO_INDEX:
            index.start_background(config.AUTO_INDEX_INTERVAL)   # restart if it had paused
    except Exception as err:
        print(f"[error] {err}\nIs '{config.EMBED_MODEL}' installed? Run: ollama pull {config.EMBED_MODEL}")


def show_notes(index):
    """Print what the background scan did since last time (one short summary, plus any problems)."""
    if index is None:
        return
    while not index.notes.empty():
        for line in index.notes.get():
            if line.startswith("(documents ready"):
                print(line.replace("(documents ready", "(documents updated in the background"))
            elif "skipped" in line or "no text" in line or "removed" in line or "paused" in line:
                print(line)


def list_documents(index):
    files = index.file_list() if index else []
    if not files:
        return "No documents are indexed yet. Put files in the Documents folder and say update documents."
    for name, pieces in files:
        print(f"  {name}  ({pieces} pieces)")
    names = [os.path.splitext(os.path.basename(n))[0] for n, _ in files]
    return f"I have {len(files)} document{'s' if len(files) != 1 else ''}: {', '.join(names)}."


def find_context(index, question):
    """Search the documents; return (context text, sources, scores) or (None, [], "")."""
    if index is None or not index.chunks:
        return None, [], ""
    import docs

    try:
        hits = index.search(question)
    except Exception as err:
        print(f"(document search failed: {err})")
        return None, [], ""
    if not hits:
        return None, [], ""
    return (docs.build_context(hits), docs.unique_sources(hits),
            ", ".join(f"{h['score']:.2f}" for h in hits))


def main():
    client = brain.make_client()
    thinking = config.THINKING
    history = []
    listener = speaker = None
    voice_mode = config.START_IN_VOICE_MODE
    # Spoken replies are remembered separately for each mode.
    speak = {"text": config.SPEAK_IN_TEXT_MODE, "voice": config.SPEAK_IN_VOICE_MODE}

    def mode():
        return "voice" if voice_mode else "text"

    if speak[mode()] or voice_mode:
        speaker = load_speaker()
    if voice_mode:
        listener = load_listener()
        voice_mode = listener is not None

    use_docs = config.USE_DOCUMENTS
    use_web = config.USE_WEB
    index = load_documents(client) if use_docs else None
    if index is not None and config.AUTO_INDEX:
        index.start_background(config.AUTO_INDEX_INTERVAL)   # quiet, never blocks the chat
    if index is not None and index.chunks:
        print(f"(documents: {len(index.files)} files indexed; new files are picked up in the background)")
    elif index is not None:
        print("(no documents indexed yet - put files in the Documents folder, they are picked up in the background)")

    print(f"{config.ASSISTANT_NAME} is ready ({config.MODEL}). Type /exit to quit, /voice to talk.\n")
    while True:
        show_notes(index)
        try:
            if voice_mode:
                print("You (voice):")
                if index:
                    index.busy.set()      # background scan waits while the microphone / Whisper are in use
                try:
                    user = listener.listen()
                finally:
                    if index:
                        index.busy.clear()
                print(f"You said: {user}" if user else "(didn't catch anything)")
                cmd = spoken_command(user)
                if cmd == "text":
                    voice_mode = False
                    print("(voice input off, back to typing)")
                    continue
                if cmd == "quit":
                    break
                if cmd in ("mute", "unmute"):
                    speak["voice"] = cmd == "unmute"
                    if speak["voice"] and speaker is None:
                        speaker = load_speaker()
                    print(f"(spoken replies {'on' if speak['voice'] else 'off'})")
                    continue
                if cmd in ("think_on", "think_off"):
                    thinking = cmd == "think_on"
                    print(f"(thinking mode {'on' if thinking else 'off'})")
                    continue
                if cmd == "index":
                    user = "/index"
                if cmd == "clear":
                    user = "/clear"
                if cmd == "web_test":
                    user = "/web test"
                if cmd in ("web_on", "web_off"):
                    user = "/web on" if cmd == "web_on" else "/web off"
                if cmd in ("docs_on", "docs_off"):
                    user = "/docs on" if cmd == "docs_on" else "/docs off"
                if cmd == "docs":
                    summary = list_documents(index)
                    print(summary)
                    if speak["voice"] and speaker:
                        speaker.say(summary)
                        speaker.wait()
                    continue
            else:
                user = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not user:
            continue
        if user == "/exit":
            break
        if user == "/clear":
            history.clear()
            print("(conversation cleared)")
            continue
        if user == "/think":
            thinking = not thinking
            print(f"(thinking mode {'on' if thinking else 'off'})")
            continue
        if user == "/mute":
            speak[mode()] = not speak[mode()]
            if speak[mode()] and speaker is None:
                speaker = load_speaker()
            print(f"(spoken replies in {mode()} mode {'on' if speak[mode()] else 'off'})")
            continue
        if user == "/index":
            if index is None:
                index = load_documents(client)
            run_index(index)
            continue
        if user == "/web test":
            print("(testing web search engines ...)")
            try:
                import websearch

                websearch.diagnose(client)
            except Exception as err:
                print(f"[error] {err}")
            continue
        if user in ("/web on", "/web off"):
            use_web = user == "/web on"
            print(f"(web search {'on' if use_web else 'off - fully offline'})")
            continue
        if user in ("/docs on", "/docs off"):
            use_docs = user == "/docs on"
            if use_docs and index is None:
                index = load_documents(client)
            print(f"(document search {'on' if use_docs else 'off'})")
            continue
        if user == "/docs":
            print(list_documents(index))
            continue
        if user == "/voice":
            if listener is None:
                listener = load_listener()
            voice_mode = listener is not None and not voice_mode
            if speak[mode()] and speaker is None:
                speaker = load_speaker()
            print(f"(voice input {'on' if voice_mode else 'off'}, "
                  f"spoken replies {'on' if speak[mode()] else 'off'})")
            continue

        history.append({"role": "user", "content": user})
        show_notes(index)
        context, sources, scores = find_context(index, user) if use_docs else (None, [], "")
        if sources:
            print(f"(checking your documents: {', '.join(sources)})")
            if config.SHOW_SCORES:
                print(f"(match scores: {scores})")
        print(f"{config.ASSISTANT_NAME}: ", end="", flush=True)
        if index:
            index.busy.set()              # background scan waits while Rika is answering
        try:
            text = reply(client, history, thinking, speaker if speak[mode()] else None, context, use_web)
        except Exception as err:
            history.pop()
            print(f"\n[error] {err}\nIs Ollama running and is '{config.MODEL}' installed?")
            continue
        finally:
            if index:
                index.busy.clear()
        history.append({"role": "assistant", "content": text})

    if index:
        index.stop()
    print("Bye!")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Rika - chat in the terminal, by text or by voice.

Commands: /voice  toggle voice input (speak instead of typing)
          In voice mode say "text mode" to go back to typing, "goodbye" to quit,
          "mute" / "unmute" to turn spoken replies off / on,
          "think mode on" / "think mode off" to switch thinking mode,
          "update documents" to rescan, "list documents" to hear what is indexed,
          "clear conversation" to reset, "test web search" to check it,
          "remember that ..." / "what do you remember" / "forget ..." for long-term memory,
          "show permissions", "allow / block / ask before web search" (or "documents")
Rika decides by herself, for each question, whether to use your documents, the web, both or neither.
          /mute   toggle spoken replies (separately for text mode and voice mode)
          /clear  reset the conversation
          /think  toggle Qwen3 thinking mode
          /index  scan the Documents folder (new or changed files only)
          /docs   list indexed documents
          /web test  check which search engines work
          /remember <fact>   /memory   /forget <number, words or all>
          /permissions                         show what Rika may do
          /permissions <web|documents> <allow|ask|deny>   /permissions reset
          /exit   quit
"""
import logging
import os
import re
import sys
import time
import warnings

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
# Keep downloaded speech models inside the project folder (D:) instead of C:\Users\...\.cache
os.environ.setdefault(
    "HF_HOME", os.path.join(os.path.dirname(os.path.abspath(__file__)), "models", "huggingface")
)

import brain
import config
import memory
import permissions
import router
import warmup

if not config.SHOW_STATUS:                # keep library warnings off the chat screen
    warnings.filterwarnings("ignore")
    logging.disable(logging.WARNING)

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
WEB_TEST_PHRASES = {"test web search", "test web", "test the web", "check web search", "web test", "test internet"}
THINK_OFF_PHRASES = {"think mode off", "thinking mode off", "turn off think mode", "turn off thinking mode",
                     "stop thinking", "fast mode", "disable thinking"}
PERMISSION_PHRASES = {"show permissions": "/permissions", "list permissions": "/permissions",
                      "what are your permissions": "/permissions", "reset permissions": "/permissions reset"}
for _words, _name in (("web search", "web"), ("the web", "web"), ("documents", "documents"),
                      ("my documents", "documents")):
    PERMISSION_PHRASES.update({f"allow {_words}": f"/permissions {_name} allow",
                               f"block {_words}": f"/permissions {_name} deny",
                               f"ask before {_words}": f"/permissions {_name} ask",
                               f"ask before using {_words}": f"/permissions {_name} ask"})


def permission_command(perms, command):
    """Carry out a /permissions command and return what to say."""
    args = command.split()[1:]
    if args == ["reset"]:
        perms.reset()
    elif len(args) == 2 and args[0] in permissions.NAMES and args[1] in permissions.LEVELS:
        perms.set(*args)
    elif args:
        return "Use: /permissions, /permissions <web|documents> <allow|ask|deny>, or /permissions reset"
    return perms.summary()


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
    if t in WEB_TEST_PHRASES:
        return "web_test"
    if t in PERMISSION_PHRASES:
        return PERMISSION_PHRASES[t]
    return None


def early_part(text):
    """Split a long unfinished first sentence at a comma, so speech can start sooner."""
    if config.SPEAK_EARLY_CHARS:
        for m in re.finditer(r"[,;:]\s", text):
            if m.start() >= config.SPEAK_EARLY_CHARS:
                return text[:m.start() + 1], text[m.end():]
    return "", text


def reply(client, history, thinking, speaker, context=None, facts=()):
    """Stream the reply to the screen and speak it sentence by sentence."""
    full, buffer = [], ""
    spoken, started = False, time.time()
    for text in brain.stream_chunks(client, history, thinking, context, facts):
        if not full and config.SHOW_STATUS:
            print(f"(first words after {time.time() - started:.1f}s) ", end="")
        print(text, end="", flush=True)
        full.append(text)
        if speaker:
            buffer += text
            parts = SENTENCE_END.split(buffer)
            for sentence in parts[:-1]:
                speaker.say(sentence)
                spoken = True
            buffer = parts[-1]
            if not spoken:
                first, buffer = early_part(buffer)
                if first:
                    speaker.say(first)
                    spoken = True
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
            if not config.SHOW_STATUS and "paused" not in line:
                continue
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

    def say(text):
        """Show a command reply, and speak it if spoken replies are on."""
        print(text)
        if speak[mode()] and speaker:
            speaker.say(text)
            speaker.wait()

    def ask(question):
        """Ask for permission in the current mode and return the answer ("" if none)."""
        answer = ""
        try:
            for _attempt in range(2):
                say(f"{config.ASSISTANT_NAME} asks: {question}" if not voice_mode else question)
                answer = listener.listen() if voice_mode else input("You: ").strip()
                if voice_mode:
                    print(f"You said: {answer}" if answer else "(didn't catch anything)")
                if permissions.parse_answer(answer):
                    break
        except (EOFError, KeyboardInterrupt):
            print()
            return "no"
        return answer

    def ask_during_reply(question):
        print("\r\033[K", end="")               # clear the waiting "Rika: " line
        answer = ask(question)
        print(f"{config.ASSISTANT_NAME}: ", end="", flush=True)
        return answer

    def confirm(question):
        return permissions.parse_answer(ask(f"{question} (yes / no)")) in ("yes", "always")

    perms = permissions.Permissions(asker=ask_during_reply)
    remembered = memory.Memory()

    warmup.start(brain.make_client)           # quiet; the first question does not wait for loading

    index = load_documents(client)
    if index is not None:
        index.allowed = lambda: perms.level("documents") != "deny"
    if index is not None and config.AUTO_INDEX:
        index.start_background(config.AUTO_INDEX_INTERVAL)   # quiet, never blocks the chat
    if not config.SHOW_STATUS:
        pass
    elif index is not None and index.chunks:
        print(f"(documents: {len(index.files)} files indexed; new files are picked up in the background)")
    elif index is not None:
        print("(no documents indexed yet - put files in the Documents folder, they are picked up in the background)")

    print(f"{config.ASSISTANT_NAME} is ready. Type /exit to quit, /voice to talk.\n")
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
                if cmd == "docs":
                    user = "/docs"
                if cmd and cmd.startswith("/permissions"):
                    user = cmd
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
        if user.split()[0] == "/permissions":
            say(permission_command(perms, user))
            continue
        answer = remembered.handle(user, confirm)
        if answer:
            say(answer)
            continue
        if user in ("/index", "/docs") and perms.level("documents") == "deny":
            say("Your documents are blocked. Say allow documents, or type /permissions documents allow.")
            continue
        if user == "/index":
            if index is None:
                index = load_documents(client)
                if index is not None:
                    index.allowed = lambda: perms.level("documents") != "deny"
            run_index(index)
            continue
        if user == "/web test":
            if not config.WEB_ENABLED or perms.level("web") == "deny":
                say("Web search is blocked, so I won't test it.")
                continue
            print("(testing web search engines ...)")
            try:
                import websearch

                websearch.diagnose(client)
            except Exception as err:
                print(f"[error] {err}")
            continue
        if user == "/docs":
            say(list_documents(index))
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

        if user.startswith("/"):
            print("(unknown command; Rika now picks documents or web by herself, just ask)")
            continue

        history.append({"role": "user", "content": user})
        show_notes(index)
        if index:
            index.busy.set()              # background scan waits while Rika is answering
        try:
            print(f"{config.ASSISTANT_NAME}: ", end="", flush=True)
            started = time.time()
            context = router.gather(client, history, index, permissions=perms, memory=remembered)
            router.status(f"(choosing and searching took {time.time() - started:.1f}s)")
            think = thinking and not (config.QUICK_SMALL_TALK and router.is_small_talk(user))
            text = reply(client, history, think, speaker if speak[mode()] else None, context,
                         remembered.texts())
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

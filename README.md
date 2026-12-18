# Rika-Local-AI-Bot

Rika is a personal AI assistant that runs on your own PC. You can type or talk to her, she speaks her replies, and for each question she decides by herself whether to answer directly, read your documents, search the web, or do both. The chat model, speech and document search run locally (the model through Ollama). Apart from one-time downloads, she goes online only for web search: she sends the search words to a search engine and opens the best result pages. You can disable that in `config.py`.

**Status:** text chat, voice and document search are built and tested. Google web search, automatic source choice, permissions and memory are built and still being tested on the PC.

## What Rika can do

- Chat with `qwen3:4b`, with the last 20 messages remembered so follow-ups work.
- Thinking mode (on by default): she reasons before answering for better answers. The reasoning is hidden; only the answer is shown.
- Voice input with Whisper (`large-v3-turbo`) and spoken replies with Piper.
- Answer questions from your PDF, Word, PowerPoint, TXT and Markdown files, and name the file (and page or slide) she used.
- Look things up on the web (Google first, other engines as backup), filter and rank the results by trust and relevance, and name the websites she used.
- Choose the source for each question herself and rewrite follow-ups into proper search queries, with no switches to flip.
- Keep the screen clean: only the answer is shown.
- Ask your permission before going online, and let you block web search or documents.
- Remember what you ask her to, even after a restart.
- Every typed command also works as a spoken command, so you never have to leave voice mode.

## Setup (Windows)

1. Install **Git**, **Python 3.11 or newer** (tick "Add Python to PATH") and **Ollama**.
2. Clone the repo (use the `version-1` branch) and set up the environment:

```powershell
cd D:\
git clone -b version-1 https://github.com/Harry-2007cmd/Rika-Local-AI-Bot.git "Rika Bot"
cd "D:\Rika Bot"
python -m venv venv
venv\Scripts\activate
pip install --no-cache-dir -r requirements.txt
pip install --no-cache-dir -r requirements-gpu.txt   # optional: NVIDIA GPU for faster speech recognition
python download_voice.py                              # one time, downloads the Piper voice (~60 MB)
```

If PowerShell blocks `activate`, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.

3. Download the two Ollama models:

```powershell
ollama pull qwen3:4b
ollama pull nomic-embed-text   # small model used for document search (~270 MB)
```

Web search uses a hidden Firefox first, then Chrome (never Edge). Run `playwright install firefox` once; Chrome must already be installed (or run `playwright install chromium` and add "chromium" to `GOOGLE_BROWSERS`).

The first time you use `/voice`, the Whisper speech model (about 1.6 GB) downloads into `models\huggingface` inside the project folder (this can take a while with nothing on screen). After the downloads, everything except web search works offline.

## Run

```powershell
cd "D:\Rika Bot"
venv\Scripts\activate
python main.py
```

To get new code later: `git pull`, then `pip install -r requirements.txt` again.

## Commands

Every typed command has a spoken version for voice mode. Say a spoken command on its own, not inside a longer sentence.

| Typed | Say (in voice mode) | What it does |
|---|---|---|
| `/voice` | (type it to start) | Switch voice input on or off. Press Enter, speak, press Enter again |
| | "text mode", "stop voice" | Go back to typing |
| `/mute` | "mute" / "unmute" | Turn spoken replies off / on. Remembered separately for text and voice mode |
| `/think` | "think mode on" / "think mode off" | Turn thinking mode on / off (on = better answers, slower) |
| `/clear` | "clear conversation", "start over" | Forget the current conversation |
| `/index` | "update documents" | Scan the `Documents` folder now. Normally not needed, because Rika does this in the background (see below) |
| `/docs` | "list documents" | List the indexed documents |
| `/web test` | "test web search" | Check which search engines work |
| `/remember <fact>` | "remember that ..." | Save a fact for good |
| `/memory` | "what do you remember" | List saved facts |
| `/forget <number or words>` | "forget number two", "forget that I like tea" | Delete one fact |
| `/forget all` | "clear memory" | Delete all facts (asks first) |
| `/permissions` | "show permissions" | Show what Rika may do |
| `/permissions web allow` / `ask` / `deny` | "allow web search", "ask before web search", "block web search" | Change web permission |
| `/permissions documents allow` / `ask` / `deny` | "allow documents", "ask before documents", "block documents" | Change document permission |
| `/permissions reset` | "reset permissions" | Back to the defaults |
| `/exit` | "goodbye", "quit" | Quit |

Spoken replies are **off** by default in text mode and **on** by default in voice mode.

## Permissions

| Capability | Default | Meaning |
|---|---|---|
| Web search | ask first | Rika shows the exact search words and waits for your answer |
| Documents | allowed | Putting a file in `Documents` is your permission to read it |

When she asks, answer **yes** (this once), **no** (not this time), **always** (stop asking) or **never** (block it). In voice mode, press Enter and say the answer. Anything unclear counts as no. Blocking documents also stops the background scan, and `/docs` and `/index` are refused. Answers that last are saved in `data\permissions.json`.

Rika also only opens ordinary public web pages from search results, never local files or addresses on your PC or home network.

## Memory

Say "remember that my project demo is on 14 December" and she will know it in later sessions too. She saves **only what you ask her to**, refuses passwords, PINs and card numbers, and keeps it as plain text in `data\memory.json` on your PC (not uploaded to GitHub). Saved facts are given to the local model when she answers, but not to the step that writes web search words, so say the detail in your question when a search needs it ("weather in Delhi"). `/clear` forgets the conversation, not the saved facts.

## How Rika decides

You never have to pick a source. For each message Rika decides: answer directly, use your documents, search the web, or both. The screen shows only her answer (which names the files or websites used). Set `SHOW_STATUS = True` in `config.py` to also see the choice, for example `(decided: web)`, and the search progress.

1. Greetings and small talk are answered at once.
2. Otherwise she takes a quick look at your documents, then the local model decides and rewrites your question into search queries, so "when was it released?" works as a follow-up.
3. Safety checks: "google ...", weather and news always search; "my notes" / "my report" and very strong matches always use your documents.
4. If she chose documents but found nothing, she tries the web (unless you asked about your own files).

You can steer one question in plain words: "without searching the web, ...", "ignore my documents, ...". Set `WEB_ENABLED = False` in `config.py` to never go online.

## Web search

Rika searches **Google first**, in a hidden browser: **Firefox first, then Chrome, never Edge** (through Playwright, each with its own separate profile in `data\google_profile_firefox` / `data\google_profile_chrome`). No window ever opens. Rika does not solve or bypass Google's "are you a robot" check: if a browser is shown it, that browser is skipped for 5 minutes and the next one is tried, then she falls back to Brave, DuckDuckGo, Startpage, Mojeek and Yahoo (`/web test` shows why Google failed). Google's terms do not allow automated searching, so keep it to normal personal use. Then she cleans up what she found before answering:

1. **Filter:** removes social-media and spam sites (Pinterest, Facebook, odd `.xyz` domains and similar) and duplicates.
2. **Authenticity:** scores each site. Official and established sources (`.gov`, `.edu`, Wikipedia, Reuters, BBC, The Hindu, Python docs and so on) score highest; forums such as Reddit and Quora score lower.
3. **Relevance:** compares each result with your question by meaning (local embedding model) and by exact words, so off-topic results drop out.
4. **Rank:** combines relevance, trust, Google's own order, agreement between different sites and (for news-like questions) freshness. Keeps the best 4, at most 2 from one site.
5. **Read:** opens the top 2 pages and picks the passages that best match your question.
6. **Answer:** names the websites she used and says so if they disagree.

Other details:
- **Freshness:** news, weather and scores only use recent results.
- **Speed:** the search browser stays open between questions, polite filler is removed from queries, a failed engine is skipped for 5 minutes, and repeat searches reuse the earlier result (10 minutes; 2 minutes for same-day topics).
- **Privacy:** only the search words go online. Rika is told never to put private details into them, and `WEB_ENABLED = False` keeps her fully offline.
- **If it isn't working:** type `/web test` (say "test web search"). It tries every engine and shows which ones work and why others failed. If Google is blocked, the next engine is used automatically.
- Your own settings in `config.py`: `TRUSTED_DOMAINS` (extra sites to trust, for example your college site), `BLOCKED_DOMAINS`, `WEB_BACKENDS` (engine order), `WEB_TOP`, `WEB_READ_PAGES`.
- Needs `pip install -r requirements.txt` (adds `playwright`, `ddgs` and `beautifulsoup4`). Run `playwright install firefox` once for the Firefox search.

## Speed

- The models load in the background at startup and stay loaded for 30 minutes (`KEEP_ALIVE`).
- Sums, clear "google ..." requests and a first question about weather or news skip the model's choosing step.
- A long first sentence starts being spoken at a comma.
- With `SHOW_STATUS = True` you see how long choosing, searching and the first words took.
- For the fastest replies say "think mode off".

## Document search

Put PDF, Word (DOCX), PowerPoint (PPTX), TXT or Markdown files in `D:\Rika Bot\Documents`. Rika watches the folder **in the background**, so new, changed or deleted files are picked up on their own while you keep chatting (only the changed files are processed). Then just ask questions normally. Rika searches your files and names the file she used in her answer. If your question has nothing to do with your files, she answers normally.

- The background scan never interrupts you: it waits a few seconds until a file has finished copying, pauses while Rika is listening or answering, and stays silent unless `SHOW_STATUS` is on or the scan fails. A question asked while it is still working uses the documents indexed so far.
- Set `AUTO_INDEX = False` in `config.py` to scan by hand with `/index` instead. If the background scan fails (for example Ollama is not running) it pauses and tells you once; `/index` restarts it.
- She can only read the folders listed in `DOCUMENT_FOLDERS` in `config.py` (by default just `Documents`). She never edits or deletes files.
- Your documents are git-ignored, so they are not uploaded to GitHub.
- Scanned PDFs and images (no selectable text) are not supported yet.
- If unrelated files keep showing up, raise `SEARCH_MIN_SCORE` (default 0.6); if she misses things that are in your files, lower it (e.g. 0.4). Set both `SHOW_STATUS = True` and `SHOW_SCORES = True` to see the match scores while tuning.

## Settings

All settings are in `config.py`:

| Setting | Meaning |
|---|---|
| `MODEL`, `OLLAMA_HOST` | Which Ollama model to use and where Ollama runs |
| `THINKING` | Thinking mode on or off at startup |
| `ASSISTANT_NAME`, `SYSTEM_PROMPT` | Rika's name and personality |
| `MAX_HISTORY_MESSAGES`, `CONTEXT_WINDOW` | How much conversation she remembers |
| `START_IN_VOICE_MODE`, `INPUT_DEVICE` | Start in voice mode; choose a microphone (list them with `python -m sounddevice`) |
| `WHISPER_MODEL`, `WHISPER_DEVICE`, `WHISPER_BEAM_SIZE` | Speech recognition quality and speed |
| `SPEAK_IN_TEXT_MODE`, `SPEAK_IN_VOICE_MODE` | Whether replies are spoken in each mode |
| `PIPER_VOICE` | Which voice file she speaks with |
| `KEEP_ALIVE`, `WARM_UP`, `QUICK_ROUTES`, `SPEAK_EARLY_CHARS` | Speed settings |
| `SHOW_STATUS` | `False` (default) shows only answers; `True` also shows what she is doing |
| `ROUTER_HINT_SCORE`, `ROUTER_STRONG_DOC`, `ROUTER_MAX_TOKENS` | How she chooses between chat, documents and web. Lower `ROUTER_STRONG_DOC` to use documents more readily |
| `WEB_ENABLED`, `WEB_BACKENDS`, `WEB_TOP`, `WEB_READ_PAGES`, `TRUSTED_DOMAINS`, `BLOCKED_DOMAINS` and other `WEB_*` | Web search settings |
| `GOOGLE_BROWSERS`, `GOOGLE_SHOW_BROWSER`, `GOOGLE_TIMEOUT`, `GOOGLE_COUNTRY` | The browser used for Google |
| `PERMISSION_DEFAULTS` | Starting permissions for web search and documents |
| `MEMORY_MAX_ITEMS`, `MEMORY_MAX_CHARS` | How much Rika can remember |
| `AUTO_INDEX`, `AUTO_INDEX_INTERVAL`, `DOCUMENT_FOLDERS`, `SEARCH_MIN_SCORE`, `SHOW_SCORES` | Document search settings |

## Troubleshooting

- **She picked the wrong source:** set `SHOW_STATUS = True` to see the `(decided: ...)` line. For one question you can say "google ...", "in my notes ...", "without searching the web, ..." or "ignore my documents, ...".
- **Google keeps blocking the hidden browsers:** nothing pops up; Rika silently uses the other search engines. `/web test` shows which browser was blocked. Searching less often helps.
- **No browser could be started (shown by `/web test`):** run `playwright install chromium`.
- **"Connection refused" or an error after your message:** Ollama isn't running. Open the Ollama app or run `ollama serve`, and check `ollama list` shows `qwen3:4b`.
- **Voice is slow to start speaking:** set `WHISPER_MODEL = "small"` and `WHISPER_BEAM_SIZE = 1` in `config.py`. Thinking mode also adds delay; say "think mode off" for faster replies.
- **Wrong microphone:** run `python -m sounddevice` and put the right device number in `INPUT_DEVICE`.
- **Web search fails:** type `/web test` to see which engines work. Check your connection and run `pip install -r requirements.txt`. Set `WEB_ENABLED = False` to stay offline.
- **Documents skipped with "No module named ...":** run `pip install -r requirements.txt`, then `/index` again.
- **Keeping downloads off the C: drive:** speech models are stored in `models\huggingface` inside the project. Use `pip install --no-cache-dir` to keep pip's temporary files off C: too.

## Project files

| File | Purpose |
|---|---|
| `main.py` | The chat loop and all commands |
| `router.py` | Decides between chat, documents and web; rewrites queries |
| `permissions.py` | What Rika may do, and asking you first |
| `memory.py` | Long-term memory |
| `brain.py` | Talks to the model and hides its reasoning text |
| `docs.py` | Document reading, indexing and search |
| `websearch.py` | Web search: filtering, ranking, page reading |
| `google_search.py` | Searches Google in the browser |
| `audio_io.py` | Microphone recording and speech-to-text |
| `tts.py` | Text-to-speech |
| `config.py` | All settings |
| `download_voice.py` | One-time voice download |
| `warmup.py` | Loads the models at startup |
| `DEMO.md` | Demo script |
| `DEVLOG.md` | Development log and next steps |

## Roadmap

1. Text chat loop (done)
2. Voice loop: faster-whisper in, Piper out (done)
3. Document / PDF search (done)
4. Web search and automatic source choice (built, being tested)
5. Permissions and memory (built, being tested)

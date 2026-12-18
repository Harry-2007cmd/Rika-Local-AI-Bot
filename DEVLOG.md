# Rika dev log

Demo to teacher: **14 Dec 2026**. Branch: `version-1`. Local folder: `D:\Rika Bot`.

## 25 Nov 2026
- Restarted the project from scratch with a fresh plan and a roadmap built backwards from the demo date.
- Stack chosen: Ollama + `qwen3:4b` (brain), faster-whisper (speech in), Piper (speech out), PyMuPDF + small embeddings + ChromaDB/FAISS (documents, planned), DuckDuckGo search (web, planned).
- Installed Ollama and tested `qwen3:4b` in the terminal.
- Created the GitHub repo and the `version-1` branch.

## 26 Nov 2026
- **Milestone 1 done:** terminal chat loop with streaming replies, history (last 20 messages), thinking mode off by default. Commands: `/clear`, `/think`, `/exit`. Tested by the user, works.
- **Milestone 2 built (voice loop):** press Enter to start and stop recording, faster-whisper `small` (CPU, int8) transcribes, Piper (Amy voice) speaks replies sentence by sentence. Commands: `/voice`, `/mute`.
- Spoken commands in voice mode: "text mode" / "stop voice" / "voice off" to return to typing, "goodbye" / "exit" / "quit" to quit.
- Silenced the Hugging Face symlink warning.
- First voice run crashed once during the initial model download; it did not happen again on the second run.
- Confirmed all components are free and open source and run offline after the one-time downloads.

## 1 Dec 2026
- Set Rika up on a new PC from GitHub (Python 3.13.7 venv works; GPU packages installed; Whisper `large-v3-turbo` on CUDA).
- Removed the extra `/no_think` text added to each message; thinking is controlled only by Ollama's `think` option (`THINKING` in `config.py`, `/think` in chat).
- Spoken replies are now separate per mode: silent in text mode, spoken in voice mode by default. New voice commands: "mute" / "be quiet" / "stop talking" and "unmute" / "start talking" / "speak again".
- **Milestone 2 tested by the user:** most tests passed (chat, memory within a session, /clear, /think, voice input, spoken replies, voice commands). Open issue: time to first spoken word feels slow; parked for now.

- Added voice commands for thinking mode: "think mode on" / "start thinking" and "think mode off" / "stop thinking" / "fast mode".
- **Milestone 3 built (document search):** new `docs.py`. Reads PDF (PyMuPDF), DOCX (python-docx), PPTX (python-pptx, slides + speaker notes), TXT and MD from the allowed folders only (`DOCUMENT_FOLDERS`, default `Documents`); links pointing outside are refused. Text is split into ~800-character pieces, embedded with `nomic-embed-text` through Ollama and saved in `data/` (plain NumPy, no database needed). `/index` re-embeds only new or changed files and drops deleted ones. Each question searches the top 4 pieces (score >= 0.5); matching excerpts are given to the model for that one question only and the files checked are shown on screen. Commands: `/index`, `/docs`, `/docs on|off`; voice: "update documents", "list documents". Tested with sample files and a fake embedding model; real test on the user's PC still to do.

## 3 Dec 2026
- **Milestone 3 tested on the PC:** slide and PDF questions found the right files (scores 0.71-0.80), "tell me a joke" used no documents. Fixed reasoning text leaking in `/think` mode (reply is held back until the reasoning ends). `SEARCH_MIN_SCORE` = 0.6.

## 3 Dec 2026 (evening)
- Thinking mode on by default; every typed command now has a spoken version (added "clear conversation", "documents on/off"); README rewritten.
- **Automatic indexing in the background** (`AUTO_INDEX`, `AUTO_INDEX_INTERVAL`): a daemon thread watches the Documents folder; it waits until files stop changing, pauses while Rika is listening or replying, swaps the finished index in one step, and reports with a single line at the next prompt. Unreadable files are reported once. `/index` still works and restarts it.
- **Design rule for all new features:** they run in the background and must never block or interrupt the chat. Wait for the user to be idle, stay quiet, report briefly at the next prompt, and fail without crashing.

## 4 Dec 2026
- **Milestone 4 built (web search):** new `websearch.py` (DuckDuckGo via `ddgs`, no account). Uses Qwen3 tool calling: the model decides when to call `web_search`; Rika shows `(searching the web: ...)` and `(read: sites)`, then answers and names the sites. Up to 2 searches per question. `/web on|off` and voice "web on" / "web off". Failure (no internet) is reported, not crashed. Tested with a stand-in model and search; the live search could not be tested from the build environment, so it needs a real test on the PC.

## 5 Dec 2026
- **Web search reworked** (the DuckDuckGo-only version did not work for the user). Google first, then Bing/Brave/DuckDuckGo/Yahoo as fallbacks (Google's official Custom Search API is closed to new users and ends 1 Jan 2027, so `ddgs` scraping is used). Pipeline: filter spam/social sites -> authenticity score (trusted domains) -> relevance (nomic-embed-text, keyword fallback) -> rank -> read the top 2 pages -> answer with named sources. Extras: freshness filter, 10-minute cache, automatic search for obvious questions ("google ...", weather, news, latest) because qwen3:4b does not always call the tool, `/web test` diagnostics with the real error per engine. Tested with stand-in engines and pages; live search could not be run from the build environment.

## 5 Dec 2026 (night)
- **Found why Google never worked:** the `ddgs` package has its Google (and Bing) engines disabled and silently uses other engines instead.
- **New `google_search.py`:** searches google.com in the installed Edge/Chrome through Playwright, with its own profile. A human-verification page opens a visible window for the user to complete; it is not bypassed.
- Optimisations: query cleanup, browser kept open, failed engines rest 5 minutes, hybrid relevance, agreement and freshness bonuses, max 2 results per site, better passage picking, shorter cache for same-day topics, web text marked as untrusted.
- Tested with a mock Google page in a real browser; live Google could not be reached from the build environment.

## 6 Dec 2026
- **Automatic routing (`router.py`):** each question is routed to chat, documents, web or both by rules plus a short JSON decision from qwen3:4b, with query rewriting for follow-ups, safety checks, and a web second chance when documents have nothing. Replaces tool calling.
- Removed `/docs on|off`, `/web on|off` and their voice commands; `WEB_ENABLED` in `config.py` is the only offline setting. Date and time are now given to the model.
- Tested with a stand-in model; routing quality with the real qwen3:4b needs testing on the PC.
- User feedback after the first routing build: unnecessary messages on screen.
- **Clean screen:** only the answer is shown. Routing, search, ranking, document and loading notes and library warnings are hidden behind `SHOW_STATUS` (default False). Errors, command replies and Google's human-check request still show.
- README and this log brought up to date.

- **Milestone 5 built (permissions and memory):** new `permissions.py` and `memory.py`. Web search asks first (yes / no / always / never, typed or spoken); documents are allowed by default; both can be set to allow, ask or deny. Memory saves only what the user asks ("remember that ..."), survives restarts, refuses passwords and card numbers, and is kept out of the web-query step. Page reading is limited to public web addresses.
- Tested with a stand-in model, search and document index; needs testing on the PC with the real model and microphone.

- **Polish, part 1 (speed):** background model warm-up, models kept loaded, quick routes for obvious questions, no thinking for greetings, earlier start of speech, timing notes under `SHOW_STATUS`. Added `DEMO.md`. Tested with stand-ins only; no real speed measurements yet.

## 18 Dec 2026
- **Think mode restored to the milestone 3 behaviour:** removed the greeting shortcut (`QUICK_SMALL_TALK`) that skipped thinking for greetings. Thinking now follows the mode exactly as before (`THINKING`, `/think`, voice commands); nothing else changed.
- **Google search reworked:** hidden browser only (no window, no manual human check). Order: Firefox, then Chrome; Edge is no longer used. Each browser has its own profile in `data/`. If Google shows its robot check, that browser is skipped for 5 minutes and the next one (then the other search engines) is used; Rika does not solve or bypass the check. Needs `playwright install firefox` once. Removed `GOOGLE_VERIFY_WAIT`.

## Status
| Milestone | Status |
|---|---|
| 1. Text chat | Done and tested |
| 2. Voice loop | Done and tested (time to first spoken word still slow, parked) |
| 3. Document / PDF search | Done and tested (PPTX, PDF, TXT; threshold 0.6 works) |
| 4. Web search (Google) | Runs on the PC; reworked with automatic routing, needs retesting |
| Automatic routing and clean screen | Built and pushed; needs testing with the real qwen3:4b |
| 5. Permissions and memory | Built and pushed; needs testing on the PC |
| Polish, rehearsal | Speed changes and demo script pushed; measure on the PC; rehearse 11-13 Dec |

## Next time
1. On the PC: `git pull`, `pip install -r requirements.txt`, `python main.py`, then `/web test`.
2. Test routing: a greeting, a sum, "summarise my project report", today's weather, a follow-up such as "what is its latest version", and "compare my report with current library archive practices". Set `SHOW_STATUS = True` to check each decision.
3. Tune `ROUTER_STRONG_DOC` / `SEARCH_MIN_SCORE` if documents are used too much or too little.
4. Check that no unwanted text appears with `SHOW_STATUS = False`.
5. Test milestone 5: ask for today's weather and answer yes / no / always; "remember that ...", restart, ask about it; `/memory`, `/forget 1`; `/permissions documents deny`, then ask about your report; repeat the commands in voice mode.
6. Polish week: reduce reply delay (routing step, time to first spoken word) — try `WHISPER_MODEL = "small"`/`"medium"`, `WHISPER_BEAM_SIZE = 1`, and keep the model warm at startup.

## Notes
- Rika reads PDF, DOCX, PPTX, TXT and Markdown from the `Documents` folder only. Scanned PDFs and images (OCR) are out of scope for now.
- The shell hook that warns about "unpushed commits" is a false alarm in the cloud session (shallow clone has no tracking ref); the remote branch was verified to match each time.

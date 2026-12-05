# Demo script (14 Dec 2026)

About 8 minutes. Rehearse it twice on the demo PC.

## Before the teacher arrives
1. Plug in the charger, close other GPU-heavy programs, check the internet and the microphone.
2. `git pull`, `venv\Scripts\activate`, `python main.py`.
3. `/permissions reset`, `/forget all`, `/clear`.
4. Type `/web test`. Run one Google search so any "are you human" check happens now.
5. Check `SHOW_STATUS = False` in `config.py`.

## Script
| # | Show | Type or say | Point to make |
|---|---|---|---|
| 1 | Chat | `hello Rika`, then `explain what a primary key is` | The model runs on this PC |
| 2 | Follow-up | `give me an example of it` | She remembers the conversation |
| 3 | Documents | `summarise my project report` | Names the file she used; files stay on the PC |
| 4 | Permission | `what's the weather in Delhi today` and answer `no`, then ask again and answer `yes` | Nothing is searched without consent |
| 5 | Follow-up search | `and tomorrow?` | She rewrites the question herself |
| 6 | Memory | `remember that my demo is on 14 December`, `/exit`, restart, `when is my demo?` | Saved only when asked |
| 7 | Voice | `/voice`, ask a question, then say "show permissions", "text mode" | Hands-on speech in and out |
| 8 | Guardrails | `remember that my password is abc123`, then `/permissions documents deny` and `summarise my report` | She refuses |

## If something fails
- No internet: say so, skip steps 4 and 5; everything else works offline.
- Microphone trouble: stay in text mode and use `/mute` to hear spoken replies.
- Slow replies: say "think mode off".

## Likely questions
- **What runs locally?** The chat model (Ollama), speech recognition (faster-whisper), voice (Piper), document search and memory.
- **What goes online?** Only search words and requests for result pages, after permission, plus one-time model downloads.
- **Limits?** Small 4B model, no scanned PDFs, Google may ask for a human check.

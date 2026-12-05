"""Decides, for every message, where the answer should come from: the model alone,
your documents, the web, or documents and web together. It also rewrites the
question into good search queries, so follow-ups like "and who made it?" work.

Order of work: obvious cases by rule (instant) -> otherwise the local model decides
(short JSON answer) -> safety checks on its decision -> fetch what is needed. If the
model's decision cannot be read, simple rules decide instead."""
import datetime
import json
import re
from dataclasses import dataclass

import config
import websearch

_SMALL_TALK = re.compile(
    r"^\W*(?:(?:hi|hii+|hello|hey|yo|ok|okay|cool|nice|great|thanks|thank you|bye|good (?:morning|afternoon|evening|night))"
    r"(?:\s+(?:rika|so much|a lot))?|how are you(?: doing)?(?: today)?|who are you|what can you do|"
    r"tell me (?:a|another) joke)(?:\W+rika)?\W*$", re.I)
_NO_WEB = re.compile(r"\b(?:without (?:searching|using|going)(?: the| on)? ?(?:web|internet|online|google)?|"
                     r"(?:do not|don'?t) (?:search|use|google)(?: the)? ?(?:web|internet|online|it|this)?|offline only|"
                     r"stay offline)\b", re.I)
_NO_DOCS = re.compile(r"\b(?:without|do not|don'?t|ignore)(?: use| using| check| checking| read| reading)?"
                      r"(?: my| the)? (?:documents?|docs|files|notes)\b", re.I)
_MY_DOCS = re.compile(r"\b(?:my|our|the uploaded|these|those) (?:documents?|docs|files?|notes|slides|pdfs?|reports?|"
                      r"study guide|presentation|ppt)\b|\bin the (?:document|pdf|report|slides)\b", re.I)
_MUST_WEB = re.compile(r"\b(?:weather|news|headlines|stock price|share price|price of|live score|"
                       r"latest (?:version|release|update)s?)\b", re.I)
_SUM = re.compile(r"^\s*(?:(?:what(?:'s| is)|calculate|compute|solve)\s+)?[\d\s.()+\-*/x^%=]*\d\s*[+\-*/x^]\s*[\d(][\d\s.()+\-*/x^%=?]*$", re.I)
# words that point back at the conversation or at the user's own things: the model has to look
_NEEDS_MODEL = re.compile(r"\b(?:it|its|that|this|these|those|he|she|they|them|his|her|their|there|same|also|"
                          r"and|compare|my|our)\b", re.I)
_FRESHNESS = ("day", "week", "month", "year", "any")

_SCHEMA = {
    "type": "object",
    "properties": {
        "use_documents": {"type": "boolean"},
        "use_web": {"type": "boolean"},
        "document_query": {"type": "string"},
        "web_query": {"type": "string"},
        "freshness": {"type": "string", "enum": list(_FRESHNESS)},
    },
    "required": ["use_documents", "use_web", "document_query", "web_query", "freshness"],
}

_PROMPT = """You are the router of a personal assistant. Do NOT answer the question. Decide where the answer must come from and reply with JSON only.

use_documents = true when the question is about the user's own files, or the document excerpts below really cover it.
use_web = true when the answer needs current or changing facts (news, weather, scores, prices, versions, who holds a position now), facts about a specific person, product, place or event you are not sure of, or the user asks to search.
Both false for greetings, chat, opinions, writing help, maths, coding help, well-known stable knowledge, and anything already answered in the conversation.
Both true when the user wants to compare or update their documents with outside information.

document_query and web_query: rewrite the last message as a short standalone search query. Replace words like "it", "that" or "he" with what they refer to in the conversation. web_query is sent to the internet: never put private details from the documents or the user's life into it. Use "" for a source you do not use.
freshness: "day" for today's weather, news or scores; "week" or "month" for recent things; otherwise "any".

Today is {today}.
Files in the user's documents: {files}
Closest document excerpts for the last message (similarity 0-1):
{excerpts}
Recent conversation:
{history}
Last message: {question}"""


@dataclass
class Plan:
    docs: bool = False
    web: bool = False
    doc_query: str = ""
    web_query: str = ""
    freshness: str = "any"
    decided_by: str = "rule"

    def label(self):
        names = [n for n, on in (("documents", self.docs), ("web", self.web)) if on]
        return " + ".join(names) or "no search needed"


def _ask_model(client, question, history, files, hits):
    recent = "\n".join(f"{m['role']}: {' '.join(m['content'].split())[:300]}" for m in history[-5:-1]) or "(none)"
    excerpts = "\n".join(f"- {h['score']:.2f} {h['file']}: {h['text'][:220]}" for h in hits[:3]) or "(none)"
    prompt = _PROMPT.format(today=f"{datetime.date.today():%d %B %Y}",
                            files=", ".join(files[:25]) or "(no documents)",
                            excerpts=excerpts, history=recent, question=question)
    resp = client.chat(model=config.MODEL, messages=[{"role": "user", "content": prompt}],
                       think=False, format=_SCHEMA, keep_alive=config.KEEP_ALIVE,
                       # same context size as the chat, otherwise Ollama reloads the model each time
                       options={"temperature": 0, "num_ctx": config.CONTEXT_WINDOW,
                                "num_predict": config.ROUTER_MAX_TOKENS})
    text = resp["message"]["content"].split("</think>")[-1]
    data = json.loads(text[text.index("{"):text.rindex("}") + 1])
    if not isinstance(data.get("use_documents"), bool) or not isinstance(data.get("use_web"), bool):
        raise ValueError("incomplete router answer")
    return data


def _query(value, fallback):
    value = " ".join(str(value or "").split()).strip(" \"'")
    return value if 2 < len(value) <= 160 else fallback


def is_small_talk(text):
    return bool(_SMALL_TALK.match(text.strip()))


def _quick(question, history, hits):
    """A Plan for questions so clear that asking the model would only add delay, else None."""
    if _SUM.match(question):
        return Plan()
    explicit = websearch.plan_search(question)
    asked = bool(websearch.EXPLICIT.match(question))
    if not explicit or hits or _NO_WEB.search(question) or _NEEDS_MODEL.search(question):
        return None
    clear = (asked and len(explicit[0].split()) >= 3) or (
        len(history) == 1 and bool(_MUST_WEB.search(question)) and len(question.split()) <= 12)
    if not clear:
        return None
    query = explicit[0] if asked else websearch.clean_query(question)
    return Plan(web=True, web_query=query, freshness=explicit[1])


def decide(client, history, files=(), hits=(), memory=None):
    """Return the Plan for the last message in history."""
    question = history[-1]["content"].strip()
    cleaned = websearch.clean_query(question)
    plan = Plan(doc_query=question, web_query=cleaned)
    no_web, no_docs = bool(_NO_WEB.search(question)), bool(_NO_DOCS.search(question))
    my_docs = bool(_MY_DOCS.search(question)) and not no_docs
    if _SMALL_TALK.match(question):
        return plan
    if config.QUICK_ROUTES:
        quick = _quick(question, history, hits)
        if quick:
            return quick

    explicit = websearch.plan_search(question)
    asked_to_search = bool(websearch.EXPLICIT.match(question))
    try:
        data = _ask_model(client, question, history, list(files), list(hits))
        plan.decided_by = "model"
        plan.docs, plan.web = data["use_documents"], data["use_web"]
        plan.doc_query = _query(data.get("document_query"), question)
        plan.web_query = _query(data.get("web_query"), cleaned)
        if data.get("freshness") in _FRESHNESS:
            plan.freshness = data["freshness"]
    except Exception:
        plan.decided_by = "fallback rules"
        plan.docs, plan.web = bool(hits), explicit is not None
        if explicit:
            plan.web_query, plan.freshness = explicit

    # safety checks: what the user said, and clear evidence, override the model
    if asked_to_search and plan.web_query == cleaned:
        plan.web_query = explicit[0]                      # drop the word "google" / "search for"
    if asked_to_search or (_MUST_WEB.search(question) and not my_docs):
        plan.web = True
        if explicit and plan.freshness == "any":
            plan.freshness = explicit[1]
    if my_docs or (hits and hits[0]["score"] >= config.ROUTER_STRONG_DOC):
        plan.docs = True
    if memory and memory.covers(question) and not (asked_to_search or _MUST_WEB.search(question)):
        no_web = True                    # a saved fact answers it: keep the question offline
    if no_web:
        plan.web = False
    if no_docs or not files:
        plan.docs = False
    return plan


def _find(index, queries, min_score=None):
    """Search the documents with each query; return the best distinct pieces."""
    best = {}
    for q in dict.fromkeys(queries):
        for h in index.search(q, min_score):
            key = (h["file"], h.get("page"), h["text"])
            if key not in best or h["score"] > best[key]["score"]:
                best[key] = h
    return sorted(best.values(), key=lambda h: -h["score"])[:config.SEARCH_TOP_K]


def status(message):
    """Behind-the-scenes notes: hidden unless SHOW_STATUS is on."""
    if config.SHOW_STATUS:
        print(f"\r\033[K{message}\n{config.ASSISTANT_NAME}: ", end="", flush=True)


def gather(client, history, index=None, notify=status, permissions=None, memory=None):
    """Decide, then collect whatever the answer needs. Returns the context text or None."""
    question = history[-1]["content"]
    files, hints = [], []
    if permissions is not None and permissions.level("documents") == "deny":
        index = None                           # blocked: do not even look
    if index is not None and index.chunks:
        files = [name for name, _ in index.file_list()]
        try:                                   # a quick look first, so the decision is informed
            hints = _find(index, [question], config.ROUTER_HINT_SCORE)
        except Exception as err:
            notify(f"(document search failed: {err})")
            files = []

    plan = decide(client, history, files, hints, memory)
    notify(f"(decided: {plan.label()})")

    parts = []
    if permissions is not None:
        wants_docs = plan.docs or bool(_MY_DOCS.search(question) and not _NO_DOCS.search(question))
        if wants_docs and not permissions.request("documents", "May I look in your documents for this?"):
            plan.docs = False
            parts.append("You are not permitted to use the user's documents for this. Say so briefly.")
    if plan.docs:
        import docs

        try:
            asked = bool(_MY_DOCS.search(question))
            hits = _find(index, [plan.doc_query, question],
                         config.ROUTER_HINT_SCORE if asked else None)
        except Exception as err:
            notify(f"(document search failed: {err})")
            hits = []
        if hits:
            notify(f"(checking your documents: {', '.join(docs.unique_sources(hits))})")
            if config.SHOW_SCORES:
                notify(f"(match scores: {', '.join(format(h['score'], '.2f') for h in hits)})")
            parts.append(docs.build_context(hits))
        else:
            notify("(nothing matching in your documents)")
            if asked:
                parts.append("The user's documents were searched and nothing matching was found. Say so.")
            elif not (plan.web or _NO_WEB.search(question) or (memory and memory.covers(question))):
                plan.web = True                # second chance: the documents did not have it
    if plan.web:
        if not config.WEB_ENABLED:
            parts.append("Web search is disabled in the settings. Say you could not search.")
        elif permissions is not None and not permissions.request(
                "web", f'May I search the web for "{plan.web_query}"?'):
            parts.append("The user did not allow a web search. Say you did not search, "
                         "and answer only if you are sure.")
        else:
            parts.append(websearch.web_search(plan.web_query, plan.freshness, notify, client))
    return "\n\n".join(parts) or None

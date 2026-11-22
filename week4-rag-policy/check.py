"""Check your Week 4 solution. No API key and no internet needed.

    python check.py start       (checks the code in start/)
    python check.py finished    (checks the finished version)

The checks pretend to be the model, so they are free, fast, and always give the
same answer. They test YOUR code: how it splits the policy, finds the right
parts, builds the prompt, and handles good and bad replies.
"""

import asyncio
import inspect
import os
import sys
import tempfile
from pathlib import Path

args = [a for a in sys.argv[1:] if not a.startswith("--")]
folder = Path(args[0]) if args else Path("start")
root = Path(__file__).resolve().parent

if not (folder / "main.py").exists():
    print(f"Can't find {folder}/main.py. Run this from the repo root: python check.py start")
    sys.exit(2)

sys.path.insert(0, str(folder.resolve()))
os.environ.pop("FAKE_LLM", None)
os.environ["POLICY_PATH"] = str(root / "policy.md")

import httpx  # noqa: E402

import answer  # noqa: E402
import chunks as chunks_module  # noqa: E402
import llm  # noqa: E402
import main  # noqa: E402
import search  # noqa: E402

results = []


def check(name, test):
    try:
        passed, detail = test()
    except Exception as error:  # a crash in your code is a failed check, not a crash of the checker
        passed, detail = False, f"{type(error).__name__}: {error}"
    results.append(passed)
    print(f"[{'PASS' if passed else 'FAIL'}] {name}")
    if not passed and detail:
        print(f"       got: {detail!r}")


# ---------- helpers ----------

POLICY = root / "policy.md"


def policy_chunks():
    return chunks_module.load_chunks(POLICY)


def scripted(*replies):
    """A fake async model that gives the replies in order. A reply that is an Exception is raised."""
    calls = []

    async def ask(system, user):
        calls.append((system, user))
        reply = replies[min(len(calls) - 1, len(replies) - 1)]
        if isinstance(reply, Exception):
            raise reply
        return reply

    ask.calls = calls
    return ask


def call(method, path, json=None, ask=None):
    async def go():
        main.app.dependency_overrides.clear()
        if ask is not None:
            main.app.dependency_overrides[main.get_ask] = lambda: ask
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.request(method, path, json=json)

    try:
        return asyncio.run(go())
    finally:
        main.app.dependency_overrides.clear()


GOOD = '{"answer": "You can return most items within 30 days of delivery.", "sources": ["policy-1"]}'
NONE = '{"answer": "I couldn\'t find that in the refund policy.", "sources": []}'
DAYS_Q = "How many days do I have to return an item?"

# ---------- 1. chunks ----------


def t_chunk_count():
    cs = policy_chunks()
    ok = len(cs) == 10 and [c.id for c in cs] == [f"policy-{i}" for i in range(1, 11)]
    return ok, [c.id for c in cs]


def t_chunk_content():
    cs = policy_chunks()
    first = cs[0]
    ok = (
        first.title == "Return window"
        and "30 days" in first.text
        and "##" not in first.text
        and "\n" not in first.text
        and all(not c.title.startswith("Northwind") for c in cs)
    )
    return ok, (first.title, first.text[:80])


def t_chunk_small_file():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "p.md"
        path.write_text("# Title\nIntro text.\n\n## One\nLine a\nLine b\n\n## Two\nOnly line\n", encoding="utf-8")
        cs = chunks_module.load_chunks(path)
    ok = [(c.id, c.title, c.text) for c in cs] == [
        ("policy-1", "One", "Line a Line b"),
        ("policy-2", "Two", "Only line"),
    ]
    return ok, cs


check("load_chunks gives one chunk per heading, numbered policy-1 to policy-10", t_chunk_count)
check("A chunk has a clean title and text, and the intro is left out", t_chunk_content)
check("load_chunks works on a small file (last chunk is not lost)", t_chunk_small_file)

# ---------- 2. search ----------


def t_tokenize():
    got = search.tokenize("Can I RETURN the shipped items?")
    return got == ["return", "shipp", "item"], got


def t_tokenize_punct():
    got = search.tokenize("Refund... within 30 days!")
    return got == ["refund", "within", "30", "day"], got


def top_title(question):
    hits = search.retrieve(question, policy_chunks())
    return hits[0].chunk.title if hits else None


def t_retrieve_days():
    got = top_title(DAYS_Q)
    return got == "Return window", got


def t_retrieve_gift():
    got = top_title("Can I get a refund on a gift card?")
    return got == "Gift cards", got


def t_retrieve_none():
    hits = search.retrieve("What is the weather in Paris?", policy_chunks())
    return hits == [], [(h.chunk.title, h.score) for h in hits]


def t_retrieve_sorted_k():
    hits = search.retrieve("return refund item days", policy_chunks(), k=2)
    scores = [h.score for h in hits]
    return len(hits) == 2 and scores == sorted(scores, reverse=True), scores


def t_retrieve_empty():
    return search.retrieve("", policy_chunks()) == [] and search.retrieve("the a an", policy_chunks()) == [], None


check("tokenize lowercases, drops filler words and stems", t_tokenize)
check("tokenize ignores punctuation and keeps numbers", t_tokenize_punct)
check("retrieve finds the Return window for a question about days", t_retrieve_days)
check("retrieve finds Gift cards for a gift card question", t_retrieve_gift)
check("retrieve returns nothing for an unrelated question", t_retrieve_none)
check("retrieve returns at most k hits, best first", t_retrieve_sorted_k)
check("retrieve returns nothing for an empty or all-filler question", t_retrieve_empty)

# ---------- 3. answer ----------


def t_answer_async():
    return inspect.iscoroutinefunction(answer.answer_question), "answer_question is not 'async def'"


def t_prompt():
    hits = search.retrieve(DAYS_Q, policy_chunks(), k=2)
    prompt = answer.build_prompt(DAYS_Q, hits)
    first = hits[0].chunk
    ok = (
        prompt.startswith("Policy excerpts:")
        and f"[{first.id}] {first.title}" in prompt
        and first.text in prompt
        and prompt.rstrip().endswith(f"Question: {DAYS_Q}")
        and prompt.index(first.id) < prompt.index("Question:")
    )
    return ok, prompt[:200]


def t_parse_ok():
    parsed = answer.parse_answer(GOOD, {"policy-1"})
    return parsed.answer.startswith("You can return") and parsed.sources == ["policy-1"], parsed


def t_parse_fenced():
    parsed = answer.parse_answer("```json\n" + GOOD + "\n```", {"policy-1"})
    return parsed.sources == ["policy-1"], parsed


def t_parse_bad():
    for text in ["not json at all", '{"nope": 1}', '{"answer": "", "sources": []}']:
        try:
            answer.parse_answer(text, {"policy-1"})
        except answer.AnswerError:
            continue
        return False, f"{text!r} was accepted"
    return True, None


def t_parse_unknown_source():
    try:
        answer.parse_answer('{"answer": "x", "sources": ["policy-9"]}', {"policy-1"})
    except answer.AnswerError as error:
        return "policy-9" in str(error), str(error)
    return False, "a made-up source was accepted"


def t_no_hits_no_call():
    ask = scripted(GOOD)
    result = asyncio.run(answer.answer_question("What is the weather in Paris?", policy_chunks(), ask))
    ok = result.found is False and result.sources == [] and result.answer == answer.NOT_FOUND and not ask.calls
    return ok, (result, len(ask.calls))


def t_found():
    ask = scripted(GOOD)
    result = asyncio.run(answer.answer_question(DAYS_Q, policy_chunks(), ask))
    system, user = ask.calls[0]
    ok = (
        result.found is True
        and result.sources == ["policy-1"]
        and "30 days" in user
        and "Question:" in user
        and "ONLY" in system
    )
    return ok, (result, user[:120])


def t_model_says_unknown():
    ask = scripted(NONE)
    result = asyncio.run(answer.answer_question(DAYS_Q, policy_chunks(), ask))
    return result.found is False and result.sources == [], result


def t_blank_question():
    try:
        asyncio.run(answer.answer_question("   ", policy_chunks(), scripted(GOOD)))
    except answer.AnswerError:
        return True, None
    return False, "no AnswerError for a blank question"


def t_llm_error_passes():
    ask = scripted(llm.LLMError("The model took too long to respond. Try again."))
    try:
        asyncio.run(answer.answer_question(DAYS_Q, policy_chunks(), ask))
    except llm.LLMError:
        return True, None
    return False, "LLMError was swallowed"


check("answer_question is async", t_answer_async)
check("build_prompt puts the excerpts, with ids, before the question", t_prompt)
check("parse_answer accepts a good reply", t_parse_ok)
check("parse_answer accepts a reply wrapped in code fences", t_parse_fenced)
check("parse_answer rejects bad JSON and the wrong shape", t_parse_bad)
check("parse_answer rejects a source the model was never given", t_parse_unknown_source)
check("With no matching text, the model is not called at all", t_no_hits_no_call)
check("A good answer is found, cites its source, and the model saw the policy", t_found)
check("If the model says it can't find it, found is False", t_model_says_unknown)
check("A blank question raises AnswerError", t_blank_question)
check("A model failure (LLMError) is not swallowed", t_llm_error_passes)

# ---------- 4. the endpoint ----------


def t_ask_ok():
    r = call("POST", "/ask", {"question": DAYS_Q}, ask=scripted(GOOD))
    body = r.json() if r.status_code == 200 else {}
    ok = r.status_code == 200 and body.get("found") is True and body.get("sources") == ["policy-1"]
    return ok, (r.status_code, r.text)


def t_ask_blank():
    r = call("POST", "/ask", {"question": "   "}, ask=scripted(GOOD))
    return r.status_code == 422, (r.status_code, r.text)


def t_ask_long():
    r = call("POST", "/ask", {"question": "x" * 301}, ask=scripted(GOOD))
    return r.status_code == 422, (r.status_code, r.text)


def t_ask_model_down():
    ask = scripted(llm.LLMError("The model took too long to respond. Try again."))
    r = call("POST", "/ask", {"question": DAYS_Q}, ask=ask)
    return r.status_code == 502 and "too long" in r.text, (r.status_code, r.text)


def t_ask_made_up_source():
    ask = scripted('{"answer": "Sure!", "sources": ["policy-9"]}')
    r = call("POST", "/ask", {"question": DAYS_Q}, ask=ask)
    return r.status_code == 502, (r.status_code, r.text)


def t_ask_unrelated():
    ask = scripted(GOOD)
    r = call("POST", "/ask", {"question": "What is the weather in Paris?"}, ask=ask)
    body = r.json() if r.status_code == 200 else {}
    ok = r.status_code == 200 and body.get("found") is False and not ask.calls
    return ok, (r.status_code, r.text, len(ask.calls))


def t_week3_still_works():
    r = call("GET", "/health")
    return r.status_code == 200 and r.json() == {"status": "ok"}, (r.status_code, r.text)


check("POST /ask answers from the policy", t_ask_ok)
check("A blank question is rejected with 422", t_ask_blank)
check("A question over 300 characters is rejected with 422", t_ask_long)
check("If the model fails, /ask answers 502", t_ask_model_down)
check("If the model cites a made-up source, /ask answers 502", t_ask_made_up_source)
check("An unrelated question gets found=false, without calling the model", t_ask_unrelated)
check("The Week 3 endpoints still work", t_week3_still_works)

# ---------- done ----------

passed = sum(results)
print(f"\n{passed} of {len(results)} checks passed")
sys.exit(0 if passed == len(results) else 1)

"""Check your Week 6 solution. No API key, no server and no internet needed.

    python check.py start       (checks the code in start/)
    python check.py finished    (checks the finished version)

The checks play the part of the model: they send your agent scripted replies,
including requests to use tools, and look at what your code does.
"""

import asyncio
import inspect
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

args = [a for a in sys.argv[1:] if not a.startswith("--")]
folder = Path(args[0]) if args else Path("start")
root = Path(__file__).resolve().parent

if not (folder / "main.py").exists():
    print(f"Can't find {folder}/main.py. Run this from the repo root: python check.py start")
    sys.exit(2)

sys.path.insert(0, str(folder.resolve()))
os.environ.pop("FAKE_LLM", None)
os.environ["FAKE_DELAY"] = "0"
os.environ["POLICY_PATH"] = str(root / "policy.md")
TMP = tempfile.TemporaryDirectory()
os.environ["DB_PATH"] = str(Path(TMP.name) / "import.db")

import anthropic  # noqa: E402
import httpx  # noqa: E402

import agent  # noqa: E402
import chunks as chunks_module  # noqa: E402
import db  # noqa: E402
import llm  # noqa: E402
import main  # noqa: E402
import tools  # noqa: E402

results = []
counter = [0]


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


def fresh():
    counter[0] += 1
    db.DB_PATH = Path(TMP.name) / f"test{counter[0]}.db"


CHUNKS = chunks_module.load_chunks(root / "policy.md")


def run(coro):
    return asyncio.run(coro)


def text(t):
    return SimpleNamespace(type="text", text=t)


def tool_use(id, name, input):
    return SimpleNamespace(type="tool_use", id=id, name=name, input=input)


def reply(*blocks, stop="end_turn"):
    return SimpleNamespace(stop_reason=stop, content=list(blocks))


def asks_for(*uses):
    return reply(*uses, stop="tool_use")


def scripted_chat(*responses):
    """A fake model. Gives the responses in order (the last one repeats). Records every call."""
    calls = []

    async def chat(system, messages, tools_):
        calls.append({"system": system, "messages": list(messages), "tools": tools_})
        response = responses[min(len(calls) - 1, len(responses) - 1)]
        if isinstance(response, Exception):
            raise response
        return response

    chat.calls = calls
    return chat


def call(method, path, json_body=None, chat=None):
    async def go():
        main.app.dependency_overrides.clear()
        if chat is not None:
            main.app.dependency_overrides[main.get_chat] = lambda: chat
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.request(method, path, json=json_body)

    try:
        return asyncio.run(go())
    finally:
        main.app.dependency_overrides.clear()


def by_name(name):
    return next((t for t in tools.TOOLS if t["name"] == name), None)


# ---------- 1. describing the tools ----------


def t_tools_names():
    names = [t.get("name") for t in tools.TOOLS]
    return sorted(names) == ["list_orders", "lookup_order", "search_policy"], names


def t_tools_shape():
    for t in tools.TOOLS:
        schema = t.get("input_schema", {})
        if schema.get("type") != "object" or not isinstance(schema.get("properties"), dict):
            return False, f"{t.get('name')}: input_schema must be an object with properties"
        if len(t.get("description", "")) < 40:
            return False, f"{t.get('name')}: the description is too short to guide the model"
        for prop in schema["properties"].values():
            if prop.get("type") != "string":
                return False, f"{t.get('name')}: expected string arguments"
    return len(tools.TOOLS) == 3, None


def t_tools_required():
    look, lst, pol = by_name("lookup_order"), by_name("list_orders"), by_name("search_policy")
    ok = (
        look["input_schema"]["properties"].keys() == {"order_id"}
        and look["input_schema"]["required"] == ["order_id"]
        and lst["input_schema"]["properties"].keys() == {"status"}
        and not lst["input_schema"].get("required")
        and pol["input_schema"]["properties"].keys() == {"question"}
        and pol["input_schema"]["required"] == ["question"]
    )
    return ok, [t["input_schema"] for t in tools.TOOLS]


def t_tools_guidance():
    look, pol = by_name("lookup_order")["description"].lower(), by_name("search_policy")["description"].lower()
    ok = "order number" in look and ("policy" in pol and "refund" in pol)
    return ok, (look, pol)


check("TOOLS has lookup_order, list_orders and search_policy", t_tools_names)
check("Every tool has a real description and a valid schema", t_tools_shape)
check("Required and optional arguments are right", t_tools_required)
check("Descriptions say what the tool is for", t_tools_guidance)

# ---------- 2. running the tools ----------


def rt(name, arguments):
    fresh()
    out = run(tools.run_tool(name, arguments, CHUNKS))
    return out, (json.loads(out) if isinstance(out, str) else None)


def t_run_lookup():
    out, data = rt("lookup_order", {"order_id": "ORD-1001"})
    return data.get("product") == "Wireless Headphones", out


def t_run_lookup_missing():
    out, data = rt("lookup_order", {"order_id": "ORD-9999"})
    return "error" in data and "not found" in data["error"], out


def t_run_lookup_trick():
    out, data = rt("lookup_order", {"order_id": "x' OR '1'='1"})
    return "error" in data, out


def t_run_list():
    _, data = rt("list_orders", {})
    _, shipped = rt("list_orders", {"status": "shipped"})
    ok = len(data) == 4 and [o["order_id"] for o in shipped] == ["ORD-1003"]
    return ok, (data, shipped)


def t_run_search():
    _, data = rt("search_policy", {"question": "How many days do I have to return an item?"})
    ex = data.get("excerpts", [])
    ok = bool(ex) and ex[0]["id"] == "policy-1" and ex[0]["title"] == "Return window" and "30 days" in ex[0]["text"]
    return ok, data


def t_run_search_none():
    _, data = rt("search_policy", {"question": "What is the weather in Paris?"})
    return data.get("excerpts") == [] and bool(data.get("note")), data


def t_run_unknown():
    _, data = rt("delete_everything", {})
    return "error" in data and "delete_everything" in data["error"], data


def t_run_bad_args():
    for name, arguments in [("lookup_order", {}), ("search_policy", {}), ("lookup_order", None)]:
        try:
            _, data = rt(name, arguments)
        except Exception as error:
            return False, f"{name} with {arguments!r} raised {error!r}"
        if "error" not in data:
            return False, f"{name} with {arguments!r} gave {data!r}"
    return True, None


def t_run_returns_str():
    out, _ = rt("list_orders", {})
    return isinstance(out, str), type(out)


check("lookup_order returns the order", t_run_lookup)
check("lookup_order for a missing order returns an error message, not a crash", t_run_lookup_missing)
check("lookup_order is safe against SQL tricks", t_run_lookup_trick)
check("list_orders lists all, or filters by status", t_run_list)
check("search_policy returns excerpts with ids", t_run_search)
check("search_policy with no match says so", t_run_search_none)
check("An unknown tool name returns an error", t_run_unknown)
check("Missing or wrong arguments return an error instead of raising", t_run_bad_args)
check("Tool results are JSON strings", t_run_returns_str)

# ---------- 3. the agent loop ----------


def t_agent_async():
    return inspect.iscoroutinefunction(agent.run_agent) and inspect.iscoroutinefunction(agent.tool_results), None


def t_agent_direct():
    chat = scripted_chat(reply(text("Hello! How can I help?")))
    fresh()
    out = run(agent.run_agent("Hi", chat, CHUNKS))
    ok = out.answer == "Hello! How can I help?" and out.tool_calls == [] and len(chat.calls) == 1
    return ok, out


def t_agent_sends_tools():
    chat = scripted_chat(reply(text("ok")))
    fresh()
    run(agent.run_agent("Hi", chat, CHUNKS))
    first = chat.calls[0]
    ok = (
        first["tools"] == tools.TOOLS
        and "tool" in first["system"].lower()
        and first["messages"] == [{"role": "user", "content": "Hi"}]
    )
    return ok, first


def t_agent_one_tool():
    chat = scripted_chat(
        asks_for(tool_use("t1", "lookup_order", {"order_id": "ORD-1002"})),
        reply(text("Your keyboard was delivered.")),
    )
    fresh()
    out = run(agent.run_agent("Where is ORD-1002?", chat, CHUNKS))
    second = chat.calls[1]["messages"]
    ok = (
        out.answer == "Your keyboard was delivered."
        and [c.name for c in out.tool_calls] == ["lookup_order"]
        and out.tool_calls[0].input == {"order_id": "ORD-1002"}
        and "Mechanical Keyboard" in out.tool_calls[0].result
        and len(second) == 3
        and second[1]["role"] == "assistant"
        and second[2]["role"] == "user"
        and second[2]["content"][0]["type"] == "tool_result"
        and second[2]["content"][0]["tool_use_id"] == "t1"
        and "Mechanical Keyboard" in second[2]["content"][0]["content"]
    )
    return ok, (out, second)


def t_agent_tool_error():
    chat = scripted_chat(
        asks_for(tool_use("t1", "lookup_order", {"order_id": "ORD-9999"})),
        reply(text("I couldn't find that order.")),
    )
    fresh()
    out = run(agent.run_agent("Where is ORD-9999?", chat, CHUNKS))
    sent_back = chat.calls[1]["messages"][2]["content"][0]["content"]
    ok = out.answer == "I couldn't find that order." and "not found" in sent_back
    return ok, (out, sent_back)


def t_agent_two_tools_one_turn():
    chat = scripted_chat(
        asks_for(
            tool_use("a", "lookup_order", {"order_id": "ORD-1001"}),
            tool_use("b", "search_policy", {"question": "return window"}),
        ),
        reply(text("done")),
    )
    fresh()
    out = run(agent.run_agent("Can I return ORD-1001?", chat, CHUNKS))
    results_msg = chat.calls[1]["messages"][2]
    ids = [r["tool_use_id"] for r in results_msg["content"]]
    ok = (
        ids == ["a", "b"]
        and len(chat.calls[1]["messages"]) == 3
        and [c.name for c in out.tool_calls] == ["lookup_order", "search_policy"]
    )
    return ok, (ids, [c.name for c in out.tool_calls])


def t_agent_two_steps():
    chat = scripted_chat(
        asks_for(tool_use("a", "lookup_order", {"order_id": "ORD-1001"})),
        asks_for(tool_use("b", "search_policy", {"question": "return window"})),
        reply(text("final")),
    )
    fresh()
    out = run(agent.run_agent("Can I return ORD-1001?", chat, CHUNKS))
    last = chat.calls[2]["messages"]
    ok = (
        out.answer == "final"
        and len(chat.calls) == 3
        and len(last) == 5
        and [m["role"] for m in last] == ["user", "assistant", "user", "assistant", "user"]
    )
    return ok, [m["role"] for m in last]


def t_agent_concurrent():
    original = agent.run_tool

    async def slow(name, arguments, chunks):
        await asyncio.sleep(0.5)
        return json.dumps({"ok": name})

    agent.run_tool = slow
    try:
        blocks = [tool_use(str(i), "lookup_order", {"order_id": "x"}) for i in range(3)]
        started = time.perf_counter()
        calls, results_ = run(agent.tool_results(blocks, CHUNKS))
        took = time.perf_counter() - started
    finally:
        agent.run_tool = original
    ok = took < 1.2 and len(calls) == 3 and [r["tool_use_id"] for r in results_] == ["0", "1", "2"]
    return ok, f"{took:.1f}s (3 tools of 0.5s should take about 0.5s, not 1.5s)"


def t_agent_ignores_text_blocks():
    blocks = [text("Let me check."), tool_use("t1", "lookup_order", {"order_id": "ORD-1001"})]
    fresh()
    calls, results_ = run(agent.tool_results(blocks, CHUNKS))
    return len(calls) == 1 and len(results_) == 1 and results_[0]["tool_use_id"] == "t1", (calls, results_)


def t_agent_runaway():
    chat = scripted_chat(asks_for(tool_use("t", "list_orders", {})))
    fresh()
    try:
        run(agent.run_agent("loop forever", chat, CHUNKS))
    except agent.AgentError as error:
        ok = len(chat.calls) == agent.MAX_STEPS and str(agent.MAX_STEPS) in str(error)
        return ok, (len(chat.calls), str(error))
    return False, "no AgentError for a runaway loop"


def t_agent_llm_error():
    chat = scripted_chat(llm.LLMError("The model took too long to respond. Try again."))
    try:
        run(agent.run_agent("hi", chat, CHUNKS))
    except llm.LLMError:
        return True, None
    return False, "LLMError was swallowed"


def t_agent_blank_and_empty():
    try:
        run(agent.run_agent("   ", scripted_chat(reply(text("x"))), CHUNKS))
    except agent.AgentError:
        pass
    else:
        return False, "blank message accepted"
    try:
        run(agent.run_agent("hi", scripted_chat(reply(text("   "))), CHUNKS))
    except agent.AgentError:
        return True, None
    return False, "empty reply accepted"


check("run_agent and tool_results are async", t_agent_async)
check("With no tool needed, the agent answers directly", t_agent_direct)
check("The model is given the system prompt, the tools and the message", t_agent_sends_tools)
check("One tool round trip: tool_use in, tool_result back with the same id", t_agent_one_tool)
check("A tool error is sent back to the model, not raised", t_agent_tool_error)
check("Two tools in one turn: both run, results go back in one message", t_agent_two_tools_one_turn)
check("Two steps in a row: the conversation keeps growing", t_agent_two_steps)
check("Several tools in one turn run at the same time", t_agent_concurrent)
check("tool_results ignores text blocks", t_agent_ignores_text_blocks)
check("A model that never stops is cut off after MAX_STEPS", t_agent_runaway)
check("A model failure (LLMError) is not swallowed", t_agent_llm_error)
check("A blank message, or an empty final reply, raises AgentError", t_agent_blank_and_empty)

# ---------- 4. the real model function (pretend client) ----------


class FakeAsyncClient:
    def __init__(self, record):
        self._record = record
        self.messages = SimpleNamespace(create=self._create)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def _create(self, **kwargs):
        self._record.update(kwargs)
        return "THE RESPONSE"


def t_chat_model():
    record = {}
    real = anthropic.AsyncAnthropic
    anthropic.AsyncAnthropic = lambda **kwargs: FakeAsyncClient(record)
    os.environ["ANTHROPIC_API_KEY"] = "test-key"
    try:
        got = run(llm.chat_model_async("SYS", [{"role": "user", "content": "hi"}], tools.TOOLS))
    finally:
        anthropic.AsyncAnthropic = real
        os.environ.pop("ANTHROPIC_API_KEY", None)
    ok = got == "THE RESPONSE" and record["tools"] == tools.TOOLS and record["system"] == "SYS"
    return ok, record


def t_chat_model_nokey():
    os.environ.pop("ANTHROPIC_API_KEY", None)
    try:
        run(llm.chat_model_async("SYS", [], []))
    except llm.LLMError as error:
        return "ANTHROPIC_API_KEY" in str(error), str(error)
    return False, "no LLMError"


check("chat_model_async passes the tools to the model", t_chat_model)
check("chat_model_async without a key tells you to set ANTHROPIC_API_KEY", t_chat_model_nokey)

# ---------- 5. the endpoint ----------


def t_endpoint_ok():
    fresh()
    chat = scripted_chat(
        asks_for(tool_use("t1", "lookup_order", {"order_id": "ORD-1003"})),
        reply(text("It has shipped.")),
    )
    r = call("POST", "/agent", {"message": "Where is ORD-1003?"}, chat=chat)
    body = r.json() if r.status_code == 200 else {}
    ok = (
        r.status_code == 200
        and body.get("answer") == "It has shipped."
        and [c["name"] for c in body.get("tool_calls", [])] == ["lookup_order"]
    )
    return ok, (r.status_code, r.text)


def t_endpoint_blank():
    r = call("POST", "/agent", {"message": "   "}, chat=scripted_chat(reply(text("x"))))
    return r.status_code == 422, (r.status_code, r.text)


def t_endpoint_llm_down():
    chat = scripted_chat(llm.LLMError("The model took too long to respond. Try again."))
    r = call("POST", "/agent", {"message": "hi"}, chat=chat)
    return r.status_code == 502 and "too long" in r.text, (r.status_code, r.text)


def t_endpoint_runaway():
    fresh()
    chat = scripted_chat(asks_for(tool_use("t", "list_orders", {})))
    r = call("POST", "/agent", {"message": "loop"}, chat=chat)
    return r.status_code == 502 and "did not finish" in r.text, (r.status_code, r.text)


def with_fake(fn):
    os.environ["FAKE_LLM"] = "1"
    try:
        return fn()
    finally:
        os.environ.pop("FAKE_LLM", None)


def t_fake_lookup():
    fresh()
    r = with_fake(lambda: call("POST", "/agent", {"message": "Where is ORD-1002?"}))
    body = r.json() if r.status_code == 200 else {}
    ok = (
        r.status_code == 200
        and [c["name"] for c in body["tool_calls"]] == ["lookup_order"]
        and "Mechanical Keyboard" in body["answer"]
    )
    return ok, (r.status_code, r.text)


def t_fake_two_tools():
    fresh()
    r = with_fake(lambda: call("POST", "/agent", {"message": "Can I still return ORD-1001? It was delivered"}))
    body = r.json() if r.status_code == 200 else {}
    ok = (
        r.status_code == 200
        and [c["name"] for c in body["tool_calls"]] == ["lookup_order", "search_policy"]
        and "[policy-1]" in body["answer"]
    )
    return ok, (r.status_code, r.text)


def t_week5_still_works():
    fresh()
    r = call("GET", "/orders/ORD-1001")
    h = call("GET", "/history")
    return r.status_code == 200 and h.status_code == 200, (r.status_code, h.status_code)


check("POST /agent returns the answer and the tool calls it made", t_endpoint_ok)
check("A blank message is rejected with 422", t_endpoint_blank)
check("If the model fails, /agent answers 502", t_endpoint_llm_down)
check("If the agent never finishes, /agent answers 502", t_endpoint_runaway)
check("End to end with the pretend model: it picks lookup_order", t_fake_lookup)
check("End to end with the pretend model: it uses two tools in a row", t_fake_two_tools)
check("The Week 5 endpoints still work", t_week5_still_works)

# ---------- done ----------

TMP.cleanup()
passed = sum(results)
print(f"\n{passed} of {len(results)} checks passed")
sys.exit(0 if passed == len(results) else 1)

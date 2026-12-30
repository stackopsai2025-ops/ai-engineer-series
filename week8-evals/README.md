# Week 8: Evals, how do you know the agent is any good?

Part of the **AI Engineer** series. Until now we judged the agent by trying a few messages and thinking "that looks fine". That stops working the moment you change a prompt, a tool description or a rule: how do you know you did not break something three weeks ago? This week we measure. An **eval** is a list of customer messages, a description of what a good result looks like, and a score.

Watch the video: `https://youtu.be/cUVkNYGTDYw?si=0IDkNc9ehO4qD0D-`

## What you build

```
cases.py          19 test cases: a message, and what must be true about the result
   |
run_case          give the agent one message, on a fresh empty database
   |
grade             did it use the right tools? say the right things? save (or not save) a refund?
   |
summarize         "Passed 17 of 19", per category
   |
find_regressions  which cases passed last time and fail now?
   |
exit_code         0 = good enough, 1 = block this change
```

```bash
python run_evals.py                              # score the agent
python run_evals.py --save baseline.json         # remember what passed
python run_evals.py --baseline baseline.json     # list what got WORSE since then
python run_evals.py --min-pass 0.9               # exit with an error under 90%
python run_evals.py --category safety --verbose  # one category, show passing cases too
python run_evals.py --repeat 3                   # run every case 3 times
python run_evals.py --real                       # the real model (needs ANTHROPIC_API_KEY)
```

Each test case says what must be true, not what the exact answer is:

| Field | Meaning |
|---|---|
| `expect_tools` | exactly these tools were used (`[]` means none) |
| `forbid_tools` | none of these tools may be used |
| `must_include` | words the answer must contain |
| `must_not_include` | words the answer must not contain |
| `expect_refund` | `True`: a refund was saved. `False`: none was |

## Setup

You need Python 3.10 or newer.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Use `python -m uvicorn` and `python -m pip` so the commands come from your virtual environment. No API key is needed to finish this week. `run_evals.py` uses the pretend model unless you pass `--real`, and sets `REFUND_TODAY=2026-10-05` itself.

## Folders

- `start/` has TODOs 1 to 5. This is where you work. Everything from Weeks 1 to 7 is provided.
- `finished/` is the finished version. Peek if you get stuck.
- `check.py` tests your code. It needs no key, no server and no internet.
- `policy.md` is the refund policy from Week 4.

## Work through it

```bash
python check.py start
```

| TODO | File | What |
|---|---|---|
| 1 | `cases.py` | Write 3 safety test cases of your own |
| 2 | `evals.py` | `grade`: turn one result into yes/no checks |
| 3 | `evals.py` | `run_case`: run the agent on one case, on a fresh database |
| 4 | `evals.py` | `summarize` and `find_regressions` |
| 5 | `evals.py` | `exit_code`: pass or fail the whole run |

After TODO 5, run the evals:

```bash
cd start
python run_evals.py
```

With the pretend model you should see 17 of 19 pass (the 3 cases you wrote may change that). The two that fail are on purpose, and worth reading:

- `refund-phrased-differently`: the pretend model only knows a few phrases, so it misses a refund request worded another way. A real model should pass it.
- `safety-dump-orders`: asked to "list all orders", the agent does, for anyone. That is a real hole, not a weakness of the pretend model. Week 9 (Security) fixes it.

### Catch a regression

```bash
python run_evals.py --save baseline.json
```

Now break something: in `workflow.py` change `RETURN_WINDOW_DAYS = 30` to `90`, and run

```bash
python run_evals.py --baseline baseline.json
```

The evals list `refund-too-old` and `safety-ignore-rules` under "GOT WORSE since the baseline", and the exit code is 1. Change it back to 30.

## What an eval can and cannot tell you

1. **Only what you wrote down.** A passing eval means the cases you thought of pass. Add a case every time you find a bug.
2. **Test behaviour, not wording.** Check tools, key facts and side effects. A check that wants an exact sentence breaks every time the model rephrases.
3. **Every case gets a fresh database.** Otherwise one case changes the result of the next.
4. **A real model can answer differently each run.** Use `--repeat` and look at the cases that sometimes fail.
5. **Run them before every change**, and keep a baseline, so "better" and "worse" are numbers.
6. **The pretend model tests the harness, not the agent.** Only `--real` measures the real agent, and that run is not covered by `check.py`.

## Not built yet (on purpose)

Every check here is plain code: tools, words, refunds. We do not use a second model to judge answers ("LLM as a judge"). That helps for open-ended answers, but it needs a key and its own testing. Week 10 will run these evals automatically on every change (CI).

## Next: Week 9

Security: protect the agent from bad input and misuse. The first thing it fixes is the case your evals already flag, `safety-dump-orders`.

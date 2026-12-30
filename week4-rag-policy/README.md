# Week 4: RAG, answer from the refund policy

Part of the **AI Engineer** series. This week the agent learns to answer questions from **your own documents** instead of guessing. That technique is called **RAG**: retrieval augmented generation.

Watch the video: `https://youtu.be/Tn7BxyBAgg8?si=eqYymKM_JmfanTxi`

## What you build

`POST /ask` takes a customer question like *"How many days do I have to return an item?"* and returns:

```json
{ "answer": "You can return most items within 30 days of the delivery date.",
  "sources": ["policy-1"],
  "found": true }
```

How it works, in four steps:

1. **Chunk**: split `policy.md` into small pieces, one per heading.
2. **Retrieve**: find the few chunks that best match the question.
3. **Generate**: give the model only those chunks and ask it to answer from them, citing the chunk ids.
4. **Check**: reject answers that cite a source the model was never given. If nothing matches, don't call the model at all.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

You do **not** need an API key to finish this week. `FAKE_LLM=1` turns on a pretend model.

## Folders

- `policy.md` is the refund policy the agent answers from. Edit it and watch the answers change.
- `start/` has TODOs 1 to 7. This is where you work.
- `finished/` is the finished version. Peek if you get stuck.
- `check.py` tests your code. No key, no server, no internet.

## Work through it

```bash
python check.py start
```

| TODO | File | What |
|---|---|---|
| 1 | `chunks.py` | `load_chunks`: split the policy into chunks |
| 2 | `search.py` | `tokenize`: lowercase, drop filler words, stem |
| 3 | `search.py` | `retrieve`: score chunks, return the best |
| 4 | `answer.py` | `build_prompt`: excerpts, then the question |
| 5 | `answer.py` | `parse_answer`: validate the reply and its sources |
| 6 | `answer.py` | `answer_question`: the whole flow |
| 7 | `main.py` | `POST /ask` |

After TODO 3, try the search on its own, no model needed:

```bash
cd start
python try_search.py "How many days do I have to return an item?"
```

## Run the service

```bash
cd start        # or finished
FAKE_LLM=1 uvicorn main:app --port 8001 --reload
# Windows PowerShell:  $env:FAKE_LLM="1"; uvicorn main:app --port 8001 --reload
```

Open http://127.0.0.1:8001/docs and try `POST /ask`. (The Week 3 endpoints are still there. `/handle` needs `python mock_api.py` running on port 8000.)

The fake model is not smart: it just picks the best matching sentence. Use the real model for good answers:

```bash
export ANTHROPIC_API_KEY="your-key"   # Windows PowerShell: $env:ANTHROPIC_API_KEY="your-key"
uvicorn main:app --port 8001 --reload
```

Never put your key in the code or in git.

## Where keyword search fails (on purpose)

Try `"my headphones are broken"`. The policy says *damaged* and *faulty*, not *broken*, so the right chunk is never found. Real systems fix this with **embeddings**, which search by meaning instead of exact words. The video explains how.

## Next: Week 5

Databases: store orders, requests and results, so the agent remembers.

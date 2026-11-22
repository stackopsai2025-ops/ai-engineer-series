import asyncio

from answer import answer_question
from chunks import load_chunks
from fake_llm import fake_ask

chunks = load_chunks("../policy.md")
question = "How many days do I have to return an item?"
print(asyncio.run(answer_question(question, chunks, fake_ask)))
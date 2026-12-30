"""Week 11 (start): count tokens, turn them into money, and keep a running total.

A model call costs money in proportion to the tokens it reads (input) and writes (output).
Every response from the model says how many of each it used, in response.usage.
"""

import os

from pydantic import BaseModel

# EXAMPLE prices, in US dollars per MILLION tokens. They are placeholders so the numbers look
# realistic. Prices change and differ by model: look up the real ones on Anthropic's pricing page
# and set PRICE_INPUT_PER_MTOK and PRICE_OUTPUT_PER_MTOK to match.
DEFAULT_INPUT_PRICE = 1.0
DEFAULT_OUTPUT_PRICE = 5.0


class Usage(BaseModel):
    """What one request to the agent used."""

    input_tokens: int = 0
    output_tokens: int = 0
    steps: int = 0          # how many times we called the model
    cost_usd: float = 0.0


def current_prices() -> tuple[float, float]:
    """(input price, output price) per million tokens, read from the environment each time."""
    return (
        float(os.environ.get("PRICE_INPUT_PER_MTOK") or DEFAULT_INPUT_PRICE),
        float(os.environ.get("PRICE_OUTPUT_PER_MTOK") or DEFAULT_OUTPUT_PRICE),
    )


def cost_usd(input_tokens: int, output_tokens: int, input_price: float, output_price: float) -> float:
    """Dollars for this many tokens. The prices are per MILLION tokens.

    TODO 1: for example 2,000 input tokens at 1.0 and 500 output tokens at 5.0 cost
    (2000 * 1.0 + 500 * 5.0) / 1,000,000 = 0.0045 dollars.
    """
    return (input_tokens * input_price + output_tokens * output_price) / 1_000_000


def tokens_of(response) -> tuple[int, int]:
    """(input tokens, output tokens) from one model response. (0, 0) if it does not say."""
    usage = getattr(response, "usage", None)
    if usage is None:
        return 0, 0
    return int(getattr(usage, "input_tokens", 0) or 0), int(getattr(usage, "output_tokens", 0) or 0)


class Tally:
    """Adds up the usage of every model call in one request."""

    def __init__(self):
        self.input_tokens = 0
        self.output_tokens = 0
        self.steps = 0

    def add(self, response) -> None:
        """Count one model response.

        TODO 2: add its tokens (use tokens_of) to the totals, and count one more step.
        """
        input_tokens, output_tokens = tokens_of(response)
        self.input_tokens += input_tokens
        self.output_tokens += output_tokens
        self.steps += 1

    def usage(self) -> Usage:
        input_price, output_price = current_prices()
        return Usage(
            input_tokens=self.input_tokens,
            output_tokens=self.output_tokens,
            steps=self.steps,
            cost_usd=round(cost_usd(self.input_tokens, self.output_tokens, input_price, output_price), 6),
        )
        
        


class Meter:
    """Provided: a running total per customer, for the /usage page. Lives in memory."""

    def __init__(self):
        self.customers: dict[str, dict] = {}

    def record(self, customer_id: str, usage: Usage, failed: bool = False) -> None:
        row = self.customers.setdefault(
            customer_id, {"calls": 0, "errors": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}
        )
        row["calls"] += 1
        row["errors"] += 1 if failed else 0
        row["input_tokens"] += usage.input_tokens
        row["output_tokens"] += usage.output_tokens
        row["cost_usd"] = round(row["cost_usd"] + usage.cost_usd, 6)

    def report(self) -> dict:
        total = {"calls": 0, "errors": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}
        for row in self.customers.values():
            for key in total:
                total[key] += row[key]
        total["cost_usd"] = round(total["cost_usd"], 6)
        return {"total": total, "customers": self.customers}

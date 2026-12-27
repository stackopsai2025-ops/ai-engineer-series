"""Week 10 (start): check the settings before the service starts.

A service that starts with a missing secret fails later, in the middle of a customer's request.
A service that checks its settings first fails at once, with a clear message. In production
that is much better: the new version never goes live, and the old one keeps running.

Settings come from environment variables (never from files in the image):

    APP_ENV             dev (default) or prod
    STAFF_API_KEY       the staff key (prod: at least 16 characters)
    ANTHROPIC_API_KEY   the model key (prod: required)
    DB_PATH             where the database file lives (prod: required, so it is a place you chose)
    FAKE_LLM            1 = the pretend model (testing only, never in prod)
    REFUND_TODAY        pretends the date (testing only, never in prod)
"""

import os

MIN_STAFF_KEY_LENGTH = 16


class ConfigError(Exception):
    """The settings are not safe to start with."""


def settings_problems(env) -> list[str]:
    """Look at a dictionary of settings (normally os.environ) and list what is wrong.

    An empty list means all good. An empty value counts as not set: Docker Compose
    sets a variable to "" when you write ${NAME:-}.

    TODO 1: write the rules.
      - APP_ENV (default "dev") must be "dev" or "prod". Anything else is a problem, and
        you can stop looking after that.
      - In dev, nothing else is checked.
      - In prod, each of these is a problem (add one message to the list for each):
          * STAFF_API_KEY is not set, or is shorter than MIN_STAFF_KEY_LENGTH (16)
          * FAKE_LLM is "1" (the pretend model must never run in prod)
          * otherwise, ANTHROPIC_API_KEY is not set
          * DB_PATH is not set
          * REFUND_TODAY is set (it pretends the date, for testing only)
    """
    problems = []
    app_env = env.get("APP_ENV") or "dev"
    if app_env not in ("dev", "prod"):
        problems.append(f"APP_ENV must be dev or prod, not {app_env!r}")
        return problems
    if app_env == "dev":
        return problems
    staff_key = env.get("STAFF_API_KEY") or ""
    if not staff_key:
        problems.append("STAFF_API_KEY is not set")
    elif len(staff_key) < MIN_STAFF_KEY_LENGTH:
        problems.append(f"STAFF_API_KEY must be at least {MIN_STAFF_KEY_LENGTH} characters")

    if env.get("FAKE_LLM") == "1":
        problems.append("FAKE_LLM=1 is not allowed in prod (it is the pretend model)")
    elif not env.get("ANTHROPIC_API_KEY"):
        problems.append("ANTHROPIC_API_KEY is not set")

    if not env.get("DB_PATH"):
        problems.append("DB_PATH is not set")
    if env.get("REFUND_TODAY"):
        problems.append("REFUND_TODAY is a testing setting and must not be set in prod")
    return problems


def check_settings(env=None) -> None:
    """Raise one ConfigError that lists every problem, or return quietly."""
    problems = settings_problems(os.environ if env is None else env)
    if problems:
        raise ConfigError("Cannot start: " + "; ".join(problems))

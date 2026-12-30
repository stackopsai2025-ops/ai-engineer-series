"""Week 9 (finished): who is asking?

The most important rule of this week: the customer is NEVER decided by the message, and never
by the model. It comes from the login key in the request header, checked by plain code.

    X-API-Key: demo-key-001      ->  CUST-001   (a customer)
    X-API-Key: <STAFF_API_KEY>   ->  staff      (can approve refunds)
"""

import hmac
import os

from fastapi import Header, HTTPException

from db import find_customer_by_key_hash, hash_key, in_db


def is_staff_key(key: str) -> bool:
    """True only if this is the staff key.

    The staff key comes from the STAFF_API_KEY environment variable. If it is not set, nobody
    is staff: we fail closed. And we compare with compare_digest, which takes the same time
    whether the first letter is wrong or the last, so a clock cannot be used to guess the key.
    """
    expected = os.environ.get("STAFF_API_KEY", "")
    if not expected:
        return False
    return hmac.compare_digest(key.encode(), expected.encode())


async def customer_for_key(key: str) -> str | None:
    """The customer id this key belongs to, or None if we do not know the key."""
    return await in_db(find_customer_by_key_hash, hash_key(key))


async def current_customer(x_api_key: str | None = Header(default=None)) -> str:
    """A FastAPI dependency: the signed-in customer's id, or a 401 if there is no valid key."""
    if x_api_key is None:
        raise HTTPException(status_code=401, detail="Missing API key. Send it in the X-API-Key header.")
    customer_id = await customer_for_key(x_api_key)
    if customer_id is None:
        raise HTTPException(status_code=401, detail="Invalid API key.")
    return customer_id


async def require_staff(x_api_key: str | None = Header(default=None)) -> None:
    """A FastAPI dependency for staff-only routes.

    401: we do not know who you are.   403: we know you, and you are not allowed.
    """
    if x_api_key is None:
        raise HTTPException(status_code=401, detail="Missing API key. Send it in the X-API-Key header.")
    if is_staff_key(x_api_key):
        return
    if await customer_for_key(x_api_key) is not None:
        raise HTTPException(status_code=403, detail="This needs a staff key.")
    raise HTTPException(status_code=401, detail="Invalid API key.")

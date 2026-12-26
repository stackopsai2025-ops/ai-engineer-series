"""Week 9 (start): who is asking?

The most important rule of this week: the customer is NEVER decided by the message, and never
by the model. It comes from the login key in the request header, checked by plain code.

    X-API-Key: demo-key-001      ->  CUST-001   (a customer)
    X-API-Key: <STAFF_API_KEY>   ->  staff      (can approve refunds)
"""

import hmac
import os

from fastapi import Header, HTTPException

from db import find_customer_by_key_hash, hash_key, in_db


# TODO 1 (part 1): is_staff_key(key) -> bool. Is this the staff key?
#
#   The staff key lives in the STAFF_API_KEY environment variable:  os.environ.get("STAFF_API_KEY", "")
#   - If it is not set (empty), return False. Nobody is staff by accident: we "fail closed".
#   - Otherwise compare with  hmac.compare_digest(key.encode(), expected.encode())
#     NOT with ==. compare_digest takes the same time however wrong the key is, so nobody
#     can guess it letter by letter by timing us.
def is_staff_key(key: str) -> bool:
    expected = os.environ.get("STAFF_API_KEY", "")
    if not expected:
        return False
    return hmac.compare_digest(key.encode(), expected.encode())


# TODO 1 (part 2): customer_for_key(key) -> the customer id, or None.
#
#   We never store keys, only their fingerprints. So: hash the key with hash_key(key), then ask
#   the database with find_customer_by_key_hash:   return await in_db(find_customer_by_key_hash, hash_key(key))
async def customer_for_key(key: str) -> str | None:
    return await in_db(find_customer_by_key_hash, hash_key(key))


# TODO 4 (part 1): current_customer(x_api_key) -> the signed-in customer's id.
#
#   FastAPI fills x_api_key from the X-API-Key header (None if the header is missing).
#   - no header:               raise HTTPException(status_code=401, detail="Missing API key. Send it in the X-API-Key header.")
#   - a key we do not know:    customer_for_key gives None -> raise HTTPException(status_code=401, detail="Invalid API key.")
#   - otherwise:               return the customer id
async def current_customer(x_api_key: str | None = Header(default=None)) -> str:
    if x_api_key is None:
        raise HTTPException(status_code=401, detail="Missing API key. Send it in the X-API-Key header.")
    customer_id = await customer_for_key(x_api_key)
    if customer_id is None:
        raise HTTPException(status_code=401, detail="Invalid API key.")
    return customer_id


# TODO 4 (part 2): require_staff(x_api_key) -> None. For routes only staff may use.
#
#   401 means "we do not know who you are".  403 means "we know you, and you may not".
#   - no header:                          401, "Missing API key. Send it in the X-API-Key header."
#   - the staff key (is_staff_key):       just return
#   - a valid CUSTOMER key:               403, "This needs a staff key."
#   - anything else:                      401, "Invalid API key."
async def require_staff(x_api_key: str | None = Header(default=None)) -> None:
    if x_api_key is None:
        raise HTTPException(status_code=401, detail="Missing API key. Send it in the X-API-Key header.")
    if is_staff_key(x_api_key):
        return
    if await customer_for_key(x_api_key) is not None:
        raise HTTPException(status_code=403, detail="This needs a staff key.")
    raise HTTPException(status_code=401, detail="Invalid API key.")

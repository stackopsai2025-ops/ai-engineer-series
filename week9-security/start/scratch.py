import asyncio, os
os.environ["STAFF_API_KEY"] = "my-secret"
from auth import is_staff_key, customer_for_key

print(is_staff_key("my-secret"), is_staff_key("guess"))
print(asyncio.run(customer_for_key("demo-key-001")), asyncio.run(customer_for_key("nope")))
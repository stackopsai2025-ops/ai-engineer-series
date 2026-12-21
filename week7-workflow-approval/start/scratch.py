import asyncio
from workflow import decide, request_refund, WorkflowError

async def main():
    refund = await request_refund("ORD-1001", "they are broken")
    print((await decide(refund.refund_id, approve=True)).status)
    try:
        await decide(refund.refund_id, approve=False)
    except WorkflowError as error:
        print(error.code, error)

asyncio.run(main())
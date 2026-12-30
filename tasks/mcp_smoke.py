import asyncio,json,sys,os
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
from tasks.evaluate import report
def payload(result):
    assert not result.isError
    if isinstance(getattr(result,"structuredContent",None),dict):return result.structuredContent
    return json.loads(next(c.text for c in result.content if hasattr(c,"text")))
async def main():
    params=StdioServerParameters(command=sys.executable,args=["-m","src.mcp_server"],env={**os.environ,"MODEL_MODE":"local"})
    async with stdio_client(params) as (r,w):
        async with ClientSession(r,w) as session:
            await session.initialize()
            names=[t.name for t in (await session.list_tools()).tools]
            assert {"ask_agent","metrics_snapshot"}<=set(names)
            result=payload(await session.call_tool("ask_agent",{"question":"What is the refund window and calculate 15% of 240?"}))
            assert result["calculation"]==36 and result["citations"]
            metrics=payload(await session.call_tool("metrics_snapshot",{}))
            assert metrics["window_size"]>=1
            report("mcp_smoke",{"tools":names,"query_success":True,"metrics_success":True,"request_id":result["request_id"]})
if __name__=="__main__":asyncio.run(asyncio.wait_for(main(),60))

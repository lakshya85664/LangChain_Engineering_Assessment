from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP
from src.service import Service,Failure,ROOT
load_dotenv(ROOT/".env")
service=Service()
mcp=FastMCP("LangChain Capstone")
@mcp.tool()
async def ask_agent(question:str)->dict:
    """Run the bounded, grounded tool-calling agent."""
    try:return await service.invoke(question)
    except Failure as exc:return {"error":exc.code}
@mcp.tool()
async def metrics_snapshot()->dict:
    """Return aggregated privacy-safe metrics and alert state."""
    return service.metrics.snapshot()
if __name__=="__main__":mcp.run(transport="stdio")

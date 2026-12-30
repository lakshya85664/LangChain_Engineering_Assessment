"""Run all task evidence, including actual agent faults; supports live smoke separately."""
import argparse,asyncio,json,re
from dataclasses import replace
from fastapi.testclient import TestClient
from src.api import create_app
from src.config import Settings
from src.service import Service,Failure,ROOT,encoder,LocalModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration,ChatResult
from tasks.evaluate import evaluate,report
class Slow(LocalModel):
    async def _agenerate(self,*a,**kw):await asyncio.sleep(.3);return await super()._agenerate(*a,**kw)
class Flaky(LocalModel):
    calls:int=0
    async def _agenerate(self,*a,**kw):
        self.calls+=1
        if self.calls==1:raise ConnectionError("synthetic")
        return await super()._agenerate(*a,**kw)
class Invalid(LocalModel):
    def _generate(self,*a,**kw):return ChatResult(generations=[ChatGeneration(message=AIMessage(content="invalid output"))])
async def fault(s,q,expected):
    t=s.trace()
    try:await s.invoke(q,t)
    except Failure as e:
        assert e.code==expected
        return {"code":e.code,"request_id":t.rid}
    raise AssertionError("Expected failure "+expected)
async def checks(live=False):
    encoder()
    settings=replace(Settings.from_env(),mode="live" if live else "local")
    s=Service(settings)
    result=await s.invoke("What is the refund window, and what is 15% of 240?")
    assert result["citations"] and result["calculation"]==36
    if live:report("live_smoke",result);return
    report("task1_agent",result)
    refusal=await s.invoke("What is the company's annual revenue?");assert refusal["refused"]
    report("task2_grounded",{"supported":result,"unsupported":refusal})
    frames=[(event,data) async for event,data in s.stream("What is the shipping fee?",s.trace())]
    assert frames[-1][0]=="done" and any(x[0]=="step" for x in frames) and any(x[0]=="delta" for x in frames)
    assert "".join(d["text"] for e,d in frames if e=="delta")==frames[-1][1]["answer"]
    report("task3_stream",{"events":[{"event":e,"data":d} for e,d in frames],"validated_done":True})
    healthy=s.metrics.snapshot();assert not healthy["alert"]["firing"]
    faults=[]
    for _ in range(3):faults.append(await fault(s,"Calculate 1/0","INVALID_EXPRESSION"))
    firing=s.metrics.snapshot();assert firing["alert"]["firing"]
    report("task4_alert",{"before":healthy,"after":firing,"faults":faults})
    (ROOT/"evidence/metrics_scrape.txt").write_text(s.metrics.scrape(),encoding="utf-8")
    guards=[]
    for cfg,model_,q,code in [
        (replace(settings,max_hops=1),None,"refund window","STEP_LIMIT"),
        (replace(settings,call_timeout=.02,request_timeout=.1,attempts=1),Slow(),"refund window","TIMEOUT"),
        (replace(settings,input_tokens=32),None,"refund window "*100,"INPUT_BUDGET"),
        (replace(settings,output_tokens=1),None,"refund window","OUTPUT_BUDGET"),
        (settings,Invalid(),"refund window","INVALID_OUTPUT")]:
        guards.append(await fault(Service(cfg,model=model_),q,code))
    retry=Service(replace(settings,backoff=.01),model=Flaky());rr=await retry.invoke("refund window");assert rr["citations"]
    marker="synthetic-private@example.invalid";red=await s.invoke("refund window "+marker)
    trace=(s.directory/f"trace_{red['request_id']}.json").read_text()
    assert marker not in trace
    pattern=re.compile(r"sk-[A-Za-z0-9_-]{20,}")
    files=list((ROOT/"src").glob("*.py"))+list((ROOT/"tasks").glob("*.py"))+list((ROOT/"tests").glob("*.py"))
    assert not any(pattern.search(p.read_text(encoding="utf-8")) for p in files)
    report("guardrails",{"failures":guards,"retry_request":rr["request_id"],"redaction_verified":True,"secret_scan":{"files":len(files),"matches":0}})
def http_checks():
    with TestClient(create_app(Service(replace(Settings.from_env(),mode="local")))) as c:
        invoke=c.post("/v1/ask",json={"question":"refund window"})
        stream=c.post("/v1/stream",json={"question":"Calculate 3+4"})
        bad=c.post("/v1/ask",json={"question":""})
        assert invoke.status_code==200 and "event: done" in stream.text and bad.status_code==422
        report("http_smoke",{"invoke":invoke.status_code,"stream":stream.status_code,"validation":bad.status_code,"ready":c.get("/readyz").status_code,"stream_body":stream.text})
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--live",action="store_true");a=p.parse_args()
    asyncio.run(checks(a.live))
    if not a.live:
        http_checks()
        result=asyncio.run(evaluate("local"));assert result["passed"]==30
    print("Verification completed")

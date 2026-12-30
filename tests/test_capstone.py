import asyncio,json
from dataclasses import replace
import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration,ChatResult
from src.api import create_app
from src.config import Settings
from src.knowledge import calculate,load_corpus,ROOT
from src.service import Service,LocalModel,Failure,encoder
from tasks.evaluate import score

@pytest.fixture
def service(tmp_path):
    encoder()
    return Service(Settings(),directory=tmp_path)

def run(s,q):return asyncio.run(s.invoke(q))
def client(s):return TestClient(create_app(s))
def test_mixed(service):
    r=run(service,"What is the refund window and calculate 15% of 240?")
    assert r["calculation"]==36 and r["citations"][0]["id"]=="P01" and not r["refused"]
    trace=json.loads(next(service.directory.glob("*.json")).read_text())
    assert {e["step"] for e in trace["events"]}>={"model","search_docs","retriever","calculator","validation"}
    assert {e["request_id"] for e in trace["events"]}=={r["request_id"]}
def test_refusal(service):
    r=run(service,"Who is the CEO?")
    assert r["answer"]=="insufficient evidence" and not r["citations"] and r["refused"]
def test_math_only(service):
    r=run(service,"Calculate 9 * 8")
    assert r["calculation"]==72 and r["citations"]==[]
@pytest.mark.parametrize("expr",["__import__('os')","2**100","1/0","[1,2]","1e100","True"])
def test_unsafe_math(expr):
    with pytest.raises((ValueError,ArithmeticError,SyntaxError)):calculate(expr)
def test_math():assert calculate("(15/100)*240")==36
def test_api_success(service):
    with client(service) as c:
        assert c.get("/healthz").status_code==c.get("/readyz").status_code==200
        assert c.post("/v1/ask",json={"question":"What is shipping fee?"}).json()["citations"][0]["id"]=="P02"
@pytest.mark.parametrize("body",[{},{"question":" "},{"question":3},{"question":"x","extra":1},{"question":"x"*2001}])
def test_bad_schema(service,body):
    with client(service) as c:assert c.post("/v1/ask",json=body).status_code==422
def test_sse(service):
    with client(service) as c:
        r=c.post("/v1/stream",json={"question":"What is refund window?"})
    frames=[(x.splitlines()[0][7:],json.loads(x.splitlines()[1][6:])) for x in r.text.strip().split("\n\n")]
    assert r.status_code==200 and "text/event-stream" in r.headers["content-type"]
    assert frames[0][0]=="step" and frames[-1][0]=="done"
    assert "".join(d["text"] for e,d in frames if e=="delta")==frames[-1][1]["answer"]
    assert frames[-1][1]["citations"][0]["id"]=="P01"
def test_sse_error(service):
    with client(service) as c:r=c.post("/v1/stream",json={"question":"Calculate 1 / 0"})
    assert "event: error" in r.text and "INVALID_EXPRESSION" in r.text and "event: done" not in r.text
def test_body_limit(service):
    with client(service) as c:assert c.post("/v1/ask",content="x"*9000).status_code==413
def test_rate_limit(service):
    service.settings=replace(service.settings,requests_per_minute=1)
    with client(service) as c:
        assert c.post("/v1/ask",json={"question":"Calculate 1+1"}).status_code==200
        assert c.post("/v1/ask",json={"question":"Calculate 1+1"}).status_code==429
class Slow(LocalModel):
    async def _agenerate(self,*a,**kw):await asyncio.sleep(.2);return await super()._agenerate(*a,**kw)
class Flaky(LocalModel):
    calls:int=0
    async def _agenerate(self,*a,**kw):
        self.calls+=1
        if self.calls==1:raise ConnectionError("synthetic transient")
        return await super()._agenerate(*a,**kw)
class AlwaysFails(LocalModel):
    async def _agenerate(self,*a,**kw):raise ConnectionError("synthetic transient")
class Invalid(LocalModel):
    def _generate(self,*a,**kw):return ChatResult(generations=[ChatGeneration(message=AIMessage(content="not json"))])
class Fabricates(LocalModel):
    def _generate(self,*a,**kw):return ChatResult(generations=[ChatGeneration(message=AIMessage(content='{"evidence_ids":["FAKE"],"use_calculation":false,"refused":false}'))])
def assert_failure(s,q,code):
    with pytest.raises(Failure) as e:run(s,q)
    assert e.value.code==code
def test_timeout(service):
    service.model=Slow();service.settings=replace(service.settings,call_timeout=.02,request_timeout=.1,attempts=1)
    assert_failure(service,"refund window","TIMEOUT")
def test_retry(service):
    service.model=Flaky();service.settings=replace(service.settings,backoff=.001)
    assert run(service,"refund window")["citations"]
    assert any(e["step"]=="retry" for p in service.directory.glob("*.json") for e in json.loads(p.read_text())["events"])
def test_retry_cap(service):
    service.model=AlwaysFails();service.settings=replace(service.settings,backoff=.001,attempts=2)
    assert_failure(service,"refund window","TRANSIENT")
    assert sum(e["step"]=="model" and e["outcome"]=="started" for p in service.directory.glob("*.json") for e in json.loads(p.read_text())["events"])==2
def test_steps(service):
    service.settings=replace(service.settings,max_hops=1)
    assert_failure(service,"refund window","STEP_LIMIT")
def test_input_budget(service):
    service.settings=replace(service.settings,input_tokens=32)
    assert_failure(service,"refund window "*100,"INPUT_BUDGET")
def test_output_budget(service):
    service.settings=replace(service.settings,output_tokens=1)
    assert_failure(service,"refund window","OUTPUT_BUDGET")
def test_invalid_output(service):
    service.model=Invalid();assert_failure(service,"refund window","INVALID_OUTPUT")
def test_fabricated_citation(service):
    service.model=Fabricates();assert_failure(service,"refund window","INVALID_CITATION_OR_CALCULATION")
def test_missing_credentials(service,monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY",raising=False);service.settings=replace(service.settings,mode="live")
    assert asyncio.run(service.ready())[0] is False
    assert_failure(service,"refund window","MISSING_CREDENTIALS")
def test_alert(service):
    for _ in range(3):run(service,"refund window")
    assert not service.metrics.snapshot()["alert"]["firing"]
    assert_failure(service,"Calculate 1/0","INVALID_EXPRESSION")
    s=service.metrics.snapshot()
    assert s["error_rate"]==.25 and s["alert"]["firing"] and s["histogram_ms"]["inf"]==4
    assert "capstone_alert_firing 1" in service.metrics.scrape()
def test_redaction(service):
    marker="synthetic-private@example.invalid"
    run(service,"refund window "+marker)
    assert marker not in "".join(p.read_text() for p in service.directory.glob("*.json"))
def test_bad_corpus(tmp_path):
    p=tmp_path/"corpus.json";p.write_text("[]")
    with pytest.raises(ValueError):load_corpus(p)
def test_evaluation_rejects_wrong_citation():
    case={"expected_ids":["P01"],"expected_calculation":None,"should_refuse":False}
    r={"citations":[],"calculation":None,"refused":False,"answer":"invented"}
    assert not score(case,r,{})["passed"]
def test_docker_contract():
    docker=(ROOT/"Dockerfile").read_text()
    assert "USER 10001:10001" in docker and "HEALTHCHECK" in docker and "COPY data" in docker

def test_readiness_failure(service):
    service.settings=replace(service.settings,force_unready=True)
    with client(service) as c:
        assert c.get("/healthz").status_code==200
        assert c.get("/readyz").status_code==503
        assert c.post("/v1/ask",json={"question":"refund window"}).status_code==503

def test_partial_heading_refusal(service):
    assert run(service,"What is the refund amount?")["refused"]

class UnknownTool(LocalModel):
    def _generate(self,*a,**kw):
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content="",tool_calls=[{"name":"unregistered","args":{},"id":"bad","type":"tool_call"}]))])

def test_unknown_tool(service):
    service.model=UnknownTool();assert_failure(service,"refund window","UNKNOWN_TOOL")

def test_request_deadline(service):
    service.model=Slow()
    service.settings=replace(service.settings,call_timeout=.03,request_timeout=.04,backoff=.03)
    assert_failure(service,"refund window","TIMEOUT")

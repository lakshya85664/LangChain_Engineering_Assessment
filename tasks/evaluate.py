import argparse,asyncio,json,math,time
from statistics import mean
from src.service import Service,ROOT,Failure,encoder
from src.config import Settings
def report(name,data):
    p=ROOT/"reports"/(name+".json");p.parent.mkdir(exist_ok=True);p.write_text(json.dumps(data,indent=2),encoding="utf-8")
    print(f"Saved {p.name}")
def score(case,result,reference):
    ids={c["id"] for c in result["citations"]}
    citations=ids==set(case["expected_ids"]) and all(c==reference.get(c["id"]) for c in result["citations"])
    wanted=case["expected_calculation"];actual=result["calculation"]
    arithmetic=actual is None if wanted is None else actual is not None and math.isclose(actual,wanted)
    refusal=result["refused"]==case["should_refuse"] and (not result["refused"] or result["answer"]=="insufficient evidence")
    grounded=all(c["quote"] in result["answer"] and "["+c["id"]+"]" in result["answer"] for c in result["citations"])
    return {"citation_correct":citations,"arithmetic_correct":arithmetic,"refusal_correct":refusal,"grounded":grounded,"passed":citations and arithmetic and refusal and grounded}
async def evaluate(mode):
    from dataclasses import replace
    s=Service(replace(Settings.from_env(),mode=mode));encoder()
    cases=json.loads((ROOT/"data/evaluation.json").read_text())
    assert len(cases)==30 and len({c["id"] for c in cases})==30
    reference={d.metadata["id"]:{**d.metadata,"quote":d.page_content} for d in s.retriever.documents}
    rows=[]
    for c in cases:
        start=time.monotonic()
        trace=s.trace()
        try:
            result=await s.invoke(c["question"],trace);row={**score(c,result,reference),"result":result}
        except Failure as e:row={"passed":False,"error":e.code}
        row.update(id=c["id"],category=c["category"],duration_ms=round((time.monotonic()-start)*1000,3),request_id=trace.rid)
        rows.append(row);print(c["id"],"PASS" if row["passed"] else "FAIL")
    times=sorted(r["duration_ms"] for r in rows);n=len(rows)
    summary={"mode":mode,"total":n,"passed":sum(r["passed"] for r in rows),"mean_latency_ms":round(mean(times),3),"p95_latency_ms":times[math.ceil(.95*n)-1],"dimensions":{k:sum(bool(r.get(k)) for r in rows)/n for k in ("citation_correct","arithmetic_correct","refusal_correct","grounded")},"cases":rows}
    report("task5_evaluation_"+mode,summary)
    print(json.dumps({k:v for k,v in summary.items() if k!="cases"},indent=2))
    return summary
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--mode",choices=["local","live"],default="local");a=p.parse_args()
    from dotenv import load_dotenv
    load_dotenv(ROOT/".env")
    result=asyncio.run(evaluate(a.mode));raise SystemExit(0 if result["passed"]==result["total"] else 1)

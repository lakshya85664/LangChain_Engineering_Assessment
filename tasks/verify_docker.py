"""Build digest-pinned image; test a real container, preserving unrelated services."""
import argparse,json,subprocess,time,uuid,urllib.request,urllib.error
from src.knowledge import ROOT
from tasks.evaluate import report
def docker(*args,timeout=90,check=True):
    r=subprocess.run(["docker",*args],cwd=ROOT,text=True,encoding="utf-8",errors="replace",capture_output=True,timeout=timeout)
    if check and r.returncode:raise RuntimeError("Docker "+args[0]+" failed: "+r.stderr[-2500:])
    return r
def http(port,path,payload=None):
    req=urllib.request.Request(f"http://127.0.0.1:{port}{path}",data=json.dumps(payload).encode() if payload is not None else None,headers={"Content-Type":"application/json"})
    with urllib.request.urlopen(req,timeout=35) as r:return r.status,r.read().decode()
def main(port):
    marker=uuid.uuid4().hex[:10];name=f"capstone-{marker}";tag=f"capstone-lab:{marker}";created=False
    try:
        docker("info")
        digest=next(line.split("=",1)[1] for line in (ROOT/"Dockerfile").read_text().splitlines() if line.startswith("ARG BASE_IMAGE="));assert "@sha256:" in digest
        docker("pull",digest,timeout=300)
        b=docker("build","--build-arg",f"BASE_IMAGE={digest}","-t",tag,".",timeout=1500)
        (ROOT/"evidence/docker_build.txt").write_text(b.stdout+b.stderr,encoding="utf-8")
        docker("create","--name",name,"-p",f"127.0.0.1:{port}:8000",tag);created=True;docker("start",name)
        end=time.monotonic()+90
        while time.monotonic()<end:
            try:
                if http(port,"/healthz")[0]==200:break
            except OSError:time.sleep(1)
        else:raise RuntimeError("Container not alive")
        ready,_=http(port,"/readyz");assert ready==200
        status,body=http(port,"/v1/ask",{"question":"What is the refund window and calculate 15% of 240?"})
        result=json.loads(body);assert status==200 and result["calculation"]==36 and result["citations"]
        stream,sse=http(port,"/v1/stream",{"question":"What is the shipping fee?"});assert stream==200 and "event: done" in sse
        _,metrics=http(port,"/metrics");assert "capstone_operations_total" in metrics
        uid=docker("exec",name,"python","-c","import os;print(os.getuid())").stdout.strip();assert uid=="10001"
        lock=docker("exec",name,"python","-m","pip","freeze").stdout;(ROOT/"evidence/container_dependency_lock.txt").write_text(lock,encoding="utf-8")
        image=docker("image","inspect","--format","{{.Id}}",tag).stdout.strip()
        docker("stop","--time","40",name,timeout=55)
        logs=docker("logs",name);log=logs.stdout+logs.stderr;(ROOT/"evidence/docker_runtime.txt").write_text(log,encoding="utf-8");assert '"event": "shutdown"' in log
        report("task5_container",{"base_digest":digest,"image_id":image,"image_tag":tag,"uid":int(uid),"liveness":200,"readiness":ready,"invoke":status,"stream":stream,"graceful_shutdown":True,"sample_result":result})
    finally:
        if created:docker("rm","-f",name,check=False)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--port",type=int,default=18180);a=p.parse_args();main(a.port)

"""Bounded HTTP surface and separate operational probes."""
from __future__ import annotations
import asyncio
from collections import deque
from contextlib import asynccontextmanager
import json
from pathlib import Path
import time
from threading import Lock

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse, PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from src.config import Settings
from src.service import Failure, Service, ROOT

class Ask(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)
    question:str=Field(min_length=1,max_length=2000)
    @field_validator("question")
    @classmethod
    def valid(cls,v):
        if any(ord(c)<32 and c not in "\t\n\r" for c in v):raise ValueError("Invalid question")
        return v

class RateLimiter:
    def __init__(self,limit,window=60,max_ips=4096):
        self.limit,self.window,self.max_ips=limit,window,max_ips
        self.clients={}
        self.lock=Lock()
    def allow(self,ip,now=None):
        now=time.monotonic() if now is None else now
        with self.lock:
            for key,queue in list(self.clients.items()):
                while queue and now-queue[0]>=self.window:queue.popleft()
                if not queue:del self.clients[key]
            if ip not in self.clients and len(self.clients)>=self.max_ips:return False
            queue=self.clients.setdefault(ip,deque())
            if len(queue)>=self.limit:return False
            queue.append(now);return True

class LimitsMiddleware:
    """Read a bounded body before validation; do not trust client-supplied forwarding headers."""
    def __init__(self,app,settings):
        self.app,self.settings=app,settings
        self.limiter=RateLimiter(settings.requests_per_minute)
    async def __call__(self,scope,receive,send):
        if scope["type"]!="http" or scope["path"] not in {"/v1/ask","/v1/stream"}:
            await self.app(scope,receive,send);return
        async def reject(code,status,headers=None):
            await JSONResponse({"error":{"code":code}},status_code=status,headers=headers)(scope,receive,send)
        if not self.limiter.allow((scope.get("client") or ("unknown",0))[0]):
            await reject("RATE_LIMIT",429,{"Retry-After":"60"});return
        body=bytearray()
        try:
            async with asyncio.timeout(self.settings.request_timeout):
                while True:
                    message=await receive()
                    if message["type"]=="http.disconnect":return
                    chunk=message.get("body",b"")
                    if len(body)+len(chunk)>self.settings.max_body:
                        await reject("BODY_TOO_LARGE",413);return
                    body.extend(chunk)
                    if not message.get("more_body",False):break
        except TimeoutError:
            await reject("BODY_TIMEOUT",408);return
        delivered=False
        async def bounded_receive():
            nonlocal delivered
            if not delivered:
                delivered=True
                return {"type":"http.request","body":bytes(body),"more_body":False}
            return await receive()
        await self.app(scope,bounded_receive,send)

def create_app(service=None):
    service=service or Service(Settings.from_env())
    @asynccontextmanager
    async def lifespan(app):
        service.accepting=True
        print(json.dumps({"event":"startup","version":service.settings.version}),flush=True)
        try:yield
        finally:
            service.accepting=False
            print(json.dumps({"event":"shutdown","version":service.settings.version}),flush=True)
    app=FastAPI(title="Capstone Lab",version=service.settings.version,lifespan=lifespan)
    app.add_middleware(LimitsMiddleware,settings=service.settings)
    @app.exception_handler(RequestValidationError)
    async def invalid(request:Request,exc:RequestValidationError):
        return JSONResponse({"error":{"code":"INVALID_REQUEST"}},status_code=422)
    @app.get("/",include_in_schema=False)
    async def ui():return FileResponse(ROOT/"src"/"ui.html")
    @app.get("/healthz")
    async def health():return {"status":"alive","version":service.settings.version}
    @app.get("/readyz")
    async def ready():
        ok,reason=await service.ready()
        return JSONResponse({"status":"ready" if ok else "not_ready","reason":reason,
                             "version":service.settings.version},status_code=200 if ok else 503)
    @app.get("/version")
    async def version():return {"version":service.settings.version,"mode":service.settings.mode}
    @app.get("/metrics")
    async def metrics():return PlainTextResponse(service.metrics.scrape())
    @app.get("/v1/metrics")
    async def snapshot():return service.metrics.snapshot()
    @app.post("/v1/ask")
    async def ask(body:Ask):
        trace=service.trace()
        try:return await service.invoke(body.question,trace)
        except Failure as exc:
            return JSONResponse({"error":{"code":exc.code},"request_id":trace.rid},status_code=exc.status)
    @app.post("/v1/stream")
    async def stream(body:Ask):
        trace=service.trace()
        async def generate():
            async for event,data in service.stream(body.question,trace):
                yield "event: "+event+"\ndata: "+json.dumps(data)+"\n\n"
        return StreamingResponse(generate(),media_type="text/event-stream",headers={
            "Cache-Control":"no-cache","X-Accel-Buffering":"no","X-Request-ID":trace.rid})
    return app

load_dotenv(ROOT/".env")
app=create_app()

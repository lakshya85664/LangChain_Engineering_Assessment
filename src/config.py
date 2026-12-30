"""Validated environment-based configuration."""
from dataclasses import dataclass
import os
import re

@dataclass(frozen=True)
class Settings:
    version: str = "1.0.0"
    mode: str = "local"
    model_name: str = "gpt-4o-mini"
    force_unready: bool = False
    max_body: int = 8192
    requests_per_minute: int = 60
    request_timeout: float = 30
    call_timeout: float = 10
    attempts: int = 3
    max_hops: int = 6
    input_tokens: int = 4000
    output_tokens: int = 600
    backoff: float = .15

    def __post_init__(self):
        if self.mode not in {"local", "live"} or not re.fullmatch(r"[A-Za-z0-9._-]{1,40}", self.version):
            raise ValueError("Invalid deployment configuration")
        if not (128 <= self.max_body <= 65536 and 1 <= self.requests_per_minute <= 1000
                and 0 < self.call_timeout <= self.request_timeout <= 120
                and 1 <= self.attempts <= 3 and 1 <= self.max_hops <= 6
                and 32 <= self.input_tokens <= 8000 and 1 <= self.output_tokens <= 1000
                and 0 <= self.backoff <= 2):
            raise ValueError("Invalid deployment limits")

    @classmethod
    def from_env(cls):
        return cls(version=os.getenv("APP_VERSION","1.0.0"), mode=os.getenv("MODEL_MODE","local"),
                   model_name=os.getenv("MODEL_NAME","gpt-4o-mini"),
                   force_unready=os.getenv("FORCE_NOT_READY","0")=="1",
                   max_body=int(os.getenv("MAX_BODY_BYTES","8192")),
                   requests_per_minute=int(os.getenv("REQUESTS_PER_MINUTE","60")),
                   request_timeout=float(os.getenv("REQUEST_TIMEOUT","30")),
                   call_timeout=float(os.getenv("CALL_TIMEOUT","10")))

from dataclasses import dataclass

import httpx


@dataclass(frozen=True)
class LLMHttpClients:
    synchronous: httpx.Client
    asynchronous: httpx.AsyncClient

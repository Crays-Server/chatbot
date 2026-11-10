from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Completion:
    text: str
    model: str
    latency_ms: float = 0
    input_tokens: int = 0
    output_tokens: int = 0


class ModelProvider(Protocol):
    def complete(self, messages: list[dict]) -> Completion: ...


class ModelUnavailable(RuntimeError):
    pass


class DisabledProvider:
    def complete(self, messages):
        raise ModelUnavailable('Model provider is not configured')

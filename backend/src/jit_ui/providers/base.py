"""Shared provider errors and model response contracts."""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, ConfigDict, model_validator

from jit_ui.domain.models import ActionFrame, ActionSpec, ConditionSpec, Observation, ProviderResponse, TaskRequest


class ProviderError(RuntimeError):
    def __init__(self, message: str, code: str = "PROVIDER_ERROR", retry_after: float | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.retry_after = retry_after
        self.usage: dict = {}
        self.validation_errors: list[dict] = []


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: ActionSpec | None = None
    done: bool = False
    completion_conditions: list[ConditionSpec] = []

    @model_validator(mode="after")
    def one_decision(self) -> "Decision":
        if self.done == (self.action is not None):
            raise ValueError("Return exactly one action or done=true")
        if self.action and self.action.action in {"fill", "select", "adjust"}:
            if self.action.value is None and not self.action.value_ref:
                raise ValueError("An input action needs value or value_ref")
        return self


class VLMProvider(Protocol):
    async def decide(
        self,
        observation: Observation,
        task: TaskRequest,
        history: list[ActionFrame],
        instruction: str = "",
    ) -> ProviderResponse: ...

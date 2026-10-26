"""Request/response models that FastAPI uses to validate data."""
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class ProjectionRequest(BaseModel):
    current_age: int = Field(..., ge=18, le=100)
    retirement_age: int = Field(..., ge=19, le=100)
    current_savings: float = Field(..., ge=0)
    annual_salary: float = Field(..., ge=0)
    contribution_rate: float = Field(..., ge=0, le=1)
    employer_match_rate: float = Field(0.5, ge=0, le=2)
    employer_match_cap: float = Field(0.06, ge=0, le=1)
    annual_return: float = Field(0.06, ge=-0.5, le=0.5)
    salary_growth: float = Field(0.02, ge=-0.5, le=0.5)
    retirement_goal: float = Field(1_000_000, gt=0)


class ProjectionResponse(BaseModel):
    final_balance: float
    total_contributions: float
    total_employer_match: float
    total_growth: float
    goal: float
    gap: float
    on_track: bool
    yearly: list[dict]


class ScenarioRequest(BaseModel):
    baseline: ProjectionRequest
    what_if: ProjectionRequest


class ExplainRequest(BaseModel):
    inputs: ProjectionRequest
    result: ProjectionResponse


class SaveScenarioRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    inputs: ProjectionRequest


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=2000)


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(..., min_length=1, max_length=40)
    inputs: ProjectionRequest
    style: Literal["simple", "detailed"] = "simple"
    mode: Literal["auto", "sample", "live"] = "auto"

    @field_validator("messages")
    @classmethod
    def last_message_from_user(cls, v):
        if v[-1].role != "user":
            raise ValueError("The last message must be from the user.")
        if not v[-1].content.strip():
            raise ValueError("Please type a question.")
        return v

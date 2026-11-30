"""Structured shapes the LLM must fill in: the plan (before acting) and the report (after)."""

from typing import Literal

from pydantic import BaseModel, Field


class PlanStep(BaseModel):
    id: int
    action: str = Field(description="What to do in this step")
    tool: str = Field(description="Tool expected to be used, or 'none' for pure reasoning")
    expected_output: str = Field(description="What a successful result looks like, used to check the step")


class Plan(BaseModel):
    understanding: str = Field(description="The goal restated in your own words")
    assumptions: list[str] = Field(description="Assumptions made where the goal is ambiguous")
    steps: list[PlanStep]
    success_criteria: str = Field(description="How you will know the whole goal is achieved")


class StepResult(BaseModel):
    step_id: int
    what_was_done: str
    tools_used: list[str]
    outcome: Literal["success", "recovered", "failed", "skipped"]
    why: str = Field(description="Why this step was done this way")


class Issue(BaseModel):
    problem: str
    recovery: str = Field(description="How the agent recovered, or why it could not")


class Report(BaseModel):
    goal: str
    summary: str
    steps: list[StepResult]
    issues: list[Issue] = Field(description="Every failure or unexpected result met during the run")
    final_answer: str = Field(description="The deliverable itself, in Markdown")
    sources: list[str] = Field(description="URLs or files the answer is based on")
    confidence: Literal["high", "medium", "low"]
    limitations: list[str]

"""Spec 015: the JSON shape of each model answer that is data, not text for the person.

OpenRouter gets the shape as a JSON schema, and the API checks the answer with these Pydantic
models. An answer that does not fit is a broken answer: the call tries again (llm.with_fallback).
The shapes check the structure only. The code that reads the answer still cleans each value, as
before: an unknown diet, an impossible number, or an id the chat never showed is dropped there.
"""

from typing import Any, Literal

from pydantic import BaseModel, Field


class ReadAnswer(BaseModel):
    """The read-the-message call (spec 007). kind must be one of the five kinds."""

    language: str = ""
    asked_language: str = ""
    kind: Literal["new", "refine", "compare", "confirm", "other"]
    search_words: str = ""
    dish_name: str = ""
    refers_to: list[Any] = Field(default_factory=list)
    count: Any = None
    always: dict[str, Any] = Field(default_factory=dict)
    this_meal: dict[str, Any] = Field(default_factory=dict)


class EstimateItem(BaseModel):
    id: int
    total_minutes: Any = None
    prep_minutes: Any = None
    cook_minutes: Any = None
    servings: Any = None
    calories: Any = None
    carbs_g: Any = None
    protein_g: Any = None
    fat_g: Any = None


class EstimateAnswer(BaseModel):
    """The estimate call (spec 009): one item for each recipe, with its id."""

    recipes: list[EstimateItem]


class TranslationAnswer(BaseModel):
    """A translated recipe, by part and line number (spec 010). A missing line is asked again later."""

    title: str | None = None
    ingredients: dict[str, Any] = Field(default_factory=dict)
    steps: dict[str, Any] = Field(default_factory=dict)
    notes: dict[str, Any] = Field(default_factory=dict)


class ReplyAnswer(BaseModel):
    """The reply call. It is text for the person, so it asks for any JSON object, not a schema. Only message must be there."""

    message: str = Field(min_length=1)
    quick_replies: Any = None
    titles: Any = None


class JudgeScore(BaseModel):
    score: int = Field(ge=1, le=5)
    reason: str = ""


class JudgeAnswer(BaseModel):
    """The judge call (spec 016): a score from 1 to 5 and a short reason for each of the three questions."""

    answered: JudgeScore
    short_and_useful: JudgeScore
    reads_well: JudgeScore

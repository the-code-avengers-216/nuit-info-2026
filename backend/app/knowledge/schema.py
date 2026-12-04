"""Knowledge-base record schema. Every record states what kind of statement it is (fact vs. projection)."""
from __future__ import annotations

from datetime import date
from enum import Enum

from pydantic import BaseModel, Field, field_validator, model_validator


class Category(str, Enum):
    politics = "politics"
    economy = "economy"
    science_technology = "science_technology"
    artificial_intelligence = "artificial_intelligence"
    environment_climate = "environment_climate"
    health = "health"
    space = "space"
    education = "education"
    sports = "sports"
    culture_society = "culture_society"
    international_organizations = "international_organizations"


class Status(str, Enum):
    documented_fact = "documented_fact"
    scheduled = "scheduled"
    announced = "announced"
    official_forecast = "official_forecast"
    projection_scenario = "projection_scenario"
    hypothetical = "hypothetical"


FACT_STATUSES = {Status.documented_fact}
KB_MIN_DATE = date(2006, 1, 1)
KB_MAX_DATE = date(2046, 12, 31)


class KBEvent(BaseModel):
    id: str = Field(pattern=r"^EVT-\d{4}-\d{4}$")
    title: str = Field(min_length=3)
    title_fr: str | None = None
    description: str = Field(min_length=10)
    category: Category
    scope: str
    start_date: date
    end_date: date | None = None
    date_precision: str = Field(pattern=r"^(day|month|year)$")
    source_name: str | None = None
    source_url: str | None = None
    status: Status
    verification: str = Field(pattern=r"^(source_cited|source_link_checked|source_link_failed|not_applicable|user_reviewed)$")
    tags: list[str] = []
    last_reviewed: date | None = None
    # curated = shipped with DocAgent; user_import = extracted from a user's document and accepted by a person
    origin: str = Field(default="curated", pattern=r"^(curated|user_import)$")

    @field_validator("source_url")
    @classmethod
    def _url(cls, v: str | None) -> str | None:
        if v is not None and not v.startswith(("https://", "http://")):
            raise ValueError("source_url must be an http(s) URL")
        return v

    @model_validator(mode="after")
    def _consistency(self) -> "KBEvent":
        if not (KB_MIN_DATE <= self.start_date <= KB_MAX_DATE):
            raise ValueError(f"{self.id}: start_date outside 2006–2046")
        if self.end_date and self.end_date < self.start_date:
            raise ValueError(f"{self.id}: end_date before start_date")
        if self.origin == "user_import":
            if not self.source_name:
                raise ValueError(f"{self.id}: an imported record must name its source document")
        elif self.status != Status.hypothetical and not self.source_url:
            raise ValueError(f"{self.id}: only hypothetical records may omit a source")
        return self

    @property
    def is_fact(self) -> bool:
        return self.status in FACT_STATUSES

    @property
    def year(self) -> int:
        return self.start_date.year

    def search_text(self) -> str:
        parts = [self.title, self.title_fr or "", self.description, self.scope, self.category.value.replace("_", " "),
                 " ".join(self.tags), str(self.year)]
        return " \n".join(parts)

    def citation(self) -> dict:
        return {
            "type": "knowledge_base", "id": self.id, "title": self.title, "date": self.start_date.isoformat(),
            "date_precision": self.date_precision, "status": self.status.value, "source_name": self.source_name,
            "source_url": self.source_url, "origin": self.origin,
        }

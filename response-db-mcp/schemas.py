from datetime import date
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Text = Annotated[str, StringConstraints(pattern=r"\S")]
Selection = Annotated[list[Text], Field(min_length=1)]


class Row(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Summary(Row):
    action_id: Text
    category: Text
    category_name: Text
    action: Text
    incident_type: Text
    applies_if: Text
    excludes_if: Text | None


class Action(Summary):
    actor_scope: Text
    steps: Text
    documents: Text | None
    deadline: Text | None
    legal_basis: Text | None
    verified_entry_url: Text | None
    reviewed_evidence: Text | None
    verified_on: date
    verification_notes: Text | None


class Agency(Row):
    service_id: Text
    organization: Text
    service_name: Text
    service_role: Text
    access_method: Text
    phone: Text | None
    ars: Text | None
    operating_hours: Text | None
    service_url: Text | None
    url_type: Text | None
    eligibility: Text
    source_ids: Text | None
    reviewed_action_ids: Text | None
    verification_status: Text
    verified_on: date
    verification_notes: Text


class Source(Row):
    source_id: Text
    publisher: Text
    site_name: Text
    document_title: Text
    section_title: Text | None
    locator: Text
    source_type: Text
    content_type: Text
    official_url: Text | None
    attachment_url: Text | None
    published_on: date | None
    content_as_of: date | None
    effective_on: date | None
    verified_on: date
    verification_status: Text
    verification_notes: Text | None
    reuse_terms: Text


class Evidence(Row):
    action_id: Text
    action: Text
    source_id: Text | None
    evidence_role: Text
    evidence_type: Text
    locator: Text
    evidence_url: Text | None
    verified_on: date
    verification_notes: Text | None


class ServiceLink(Row):
    action_id: Text
    service_id: Text


class Page(BaseModel):
    total_count: int = 0
    returned_count: int = 0
    truncated: bool = False
    next_offset: int | None = None


class Listing(BaseModel):
    action_id: Text
    category: Text
    action: Text


class Catalog(Page):
    actions: list[Listing]
    invalid_categories: list[str]


class Lookup(Page):
    invalid_action_ids: list[str]


class Details(Lookup):
    actions: list[Action]


class Contacts(Lookup):
    agencies: dict[str, Agency]
    service_ids_by_action: dict[str, list[str]]


class References(Lookup):
    sources: dict[str, Source]
    evidence_by_action: dict[str, list[Evidence]]

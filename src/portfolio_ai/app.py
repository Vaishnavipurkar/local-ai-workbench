from __future__ import annotations

import json
import os
import re
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CATALOG = ROOT / "data" / "catalog.json"


class AskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=2000)


class ProposalRequest(BaseModel):
    entity_id: str = Field(min_length=1, max_length=100)
    request: str = Field(min_length=5, max_length=2000)


class Catalog:
    def __init__(self, path: Path):
        self.path = path

    def read(self) -> dict[str, Any]:
        return json.loads(self.path.read_text(encoding="utf-8"))

    def entity(self, entity_id: str) -> dict[str, Any]:
        for entity in self.read().get("entities", []):
            if entity["id"] == entity_id:
                return entity
        raise KeyError(f"Unknown entity: {entity_id}")

    def search(self, query: str, limit: int = 3) -> list[dict[str, Any]]:
        words = {
            word.lower()
            for word in re.findall(r"[a-zA-Z0-9_]+", query)
            if len(word) > 2
        }
        if not words:
            return []

        ranked: list[tuple[int, dict[str, Any]]] = []
        for entity in self.read().get("entities", []):
            text = json.dumps(entity).lower()
            score = sum(text.count(word) for word in words)
            if score:
                ranked.append((score, entity))

        ranked.sort(key=lambda item: item[0], reverse=True)
        return [entity for _, entity in ranked[:limit]]

    def update_description(self, entity_id: str, expected: str, replacement: str) -> None:
        data = self.read()
        entity = next(
            (item for item in data.get("entities", []) if item["id"] == entity_id),
            None,
        )
        if entity is None:
            raise KeyError(f"Unknown entity: {entity_id}")

        # Refuse to overwrite a description changed since this proposal was created.
        if entity["description"] != expected:
            raise ValueError("The entity changed after this proposal was created.")

        entity["description"] = replacement
        temporary_path = self.path.with_suffix(".tmp")
        temporary_path.write_text(
            json.dumps(data, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary_path, self.path)


@dataclass
class Proposal:
    id: str
    entity_id: str
    request: str
    before: str
    after: str
    status: str = "pending"


class Workbench:
    """In-memory proposal tracking for this single-process demo."""

    def __init__(self, catalog: Catalog):
        self.catalog = catalog
        self.proposals: dict[str, Proposal] = {}

    def propose(
        self, entity_id: str, request: str, proposed_description: str
    ) -> Proposal:
        entity = self.catalog.entity(entity_id)
        proposed_description = proposed_description.strip()

        if not proposed_description or len(proposed_description) > 500:
            raise ValueError("Proposed description must be 1–500 characters.")
        if proposed_description == entity["description"]:
            raise ValueError("The proposal does not change the current description.")

        proposal = Proposal(
            id=str(uuid.uuid4()),
            entity_id=entity_id,
            request=request,
            before=entity["description"],
            after=proposed_description,
        )
        self.proposals[proposal.id] = proposal
        return proposal

    def get(self, proposal_id: str) -> Proposal:
        try:
            return self.proposals[proposal_id]
        except KeyError:
            raise KeyError(f"Unknown proposal: {proposal_id}") from None

    def approve(self, proposal_id: str) -> Proposal:
        proposal = self.get(proposal_id)
        if proposal.status != "pending":
            raise ValueError("Only pending proposals can be approved.")
        proposal.status = "approved"
        return proposal

    def apply(self, proposal_id: str) -> Proposal:
        proposal = self.get(proposal_id)
        if proposal.status != "approved":
            raise ValueError("Approve the proposal before applying it.")

        self.catalog.update_description(
            proposal.entity_id,
            expected=proposal.before,
            replacement=proposal.after,
        )
        proposal.status = "applied"
        return proposal


class Ollama:
    def __init__(self, url: str, model: str):
        self.url = url.rstrip("/")
        self.model = model

    async def chat(self, prompt: str) -> str:
        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.post(
                f"{self.url}/api/chat",
                json={
                    "model": self.model,
                    "stream": False,
                    "messages": [{"role": "user", "content": prompt}],
                },
            )
            response.raise_for_status()
            return response.json()["message"]["content"]

    async def draft_description(
        self, entity: dict[str, Any], request: str
    ) -> str:
        prompt = f"""
You are drafting a description for a fictional demo application's entity.
Return only a JSON object with one string property named "description".
Do not change the entity name or fields. Do not claim facts not present below.
Keep the description under 500 characters.

Current entity:
{json.dumps(entity, indent=2)}

Requested improvement:
{request}
"""
        result = await self.chat(prompt)
        try:
            description = json.loads(result)["description"]
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            raise ValueError("The model did not return valid description JSON.") from exc
        if not isinstance(description, str):
            raise ValueError("The model's description must be a string.")
        return description


def create_app() -> FastAPI:
    catalog_path = Path(os.getenv("CATALOG_PATH", str(DEFAULT_CATALOG))).resolve()
    catalog = Catalog(catalog_path)
    workbench = Workbench(catalog)
    ollama = Ollama(
        os.getenv("OLLAMA_URL", "http://localhost:11434"),
        os.getenv("OLLAMA_MODEL", "qwen2.5-coder:7b"),
    )

    app = FastAPI(title="Local AI Workbench", version="0.1.0")
    app.state.catalog = catalog
    app.state.workbench = workbench
    app.state.ollama = ollama

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/assistant/ask")
    async def ask(body: AskRequest) -> dict[str, Any]:
        sources = catalog.search(body.question)
        if not sources:
            return {
                "answer": "I couldn't find relevant information in the sample catalog.",
                "sources": [],
            }

        prompt = f"""
Answer the user's question using only the supplied catalog context.
If the context does not contain the answer, say so. Do not invent fields or behavior.

Catalog context:
{json.dumps(sources, indent=2)}

Question:
{body.question}
"""
        try:
            answer = await ollama.chat(prompt)
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Could not reach Ollama at {ollama.url}.",
            ) from exc

        return {
            "answer": answer,
            "sources": [
                {"id": entity["id"], "name": entity["name"]}
                for entity in sources
            ],
        }

    @app.post("/workbench/proposals")
    async def create_proposal(body: ProposalRequest) -> dict[str, Any]:
        try:
            entity = catalog.entity(body.entity_id)
            draft = await ollama.draft_description(entity, body.request)
            proposal = workbench.propose(body.entity_id, body.request, draft)
            return asdict(proposal)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Could not reach Ollama at {ollama.url}.",
            ) from exc

    @app.get("/workbench/proposals/{proposal_id}")
    async def get_proposal(proposal_id: str) -> dict[str, Any]:
        try:
            return asdict(workbench.get(proposal_id))
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/workbench/proposals/{proposal_id}/approve")
    async def approve_proposal(proposal_id: str) -> dict[str, Any]:
        try:
            return asdict(workbench.approve(proposal_id))
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/workbench/proposals/{proposal_id}/apply")
    async def apply_proposal(proposal_id: str) -> dict[str, Any]:
        try:
            return asdict(workbench.apply(proposal_id))
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    return app


app = create_app()

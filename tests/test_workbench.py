import json

import pytest

from portfolio_ai.app import Catalog, Workbench


@pytest.fixture
def setup_workbench(tmp_path):
    catalog_path = tmp_path / "catalog.json"
    catalog_path.write_text(
        json.dumps(
            {
                "entities": [
                    {
                        "id": "customer",
                        "name": "Customer",
                        "description": "Stores customer records.",
                        "fields": [],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    catalog = Catalog(catalog_path)
    return catalog, Workbench(catalog)


def test_proposal_cannot_be_applied_before_approval(setup_workbench):
    _, workbench = setup_workbench
    proposal = workbench.propose(
        "customer",
        "Clarify the description",
        "Stores people and organizations receiving services.",
    )

    with pytest.raises(ValueError, match="Approve"):
        workbench.apply(proposal.id)


def test_approved_proposal_can_be_applied(setup_workbench):
    catalog, workbench = setup_workbench
    proposal = workbench.propose(
        "customer",
        "Clarify the description",
        "Stores people and organizations receiving services.",
    )

    workbench.approve(proposal.id)
    applied = workbench.apply(proposal.id)

    assert applied.status == "applied"
    assert catalog.entity("customer")["description"] == proposal.after


def test_rejects_stale_proposal(setup_workbench):
    catalog, workbench = setup_workbench
    proposal = workbench.propose(
        "customer",
        "Clarify the description",
        "Stores people and organizations receiving services.",
    )
    workbench.approve(proposal.id)

    # Simulate another editor changing the file before this proposal is applied.
    data = catalog.read()
    data["entities"][0]["description"] = "Updated elsewhere."
    catalog.path.write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(ValueError, match="changed"):
        workbench.apply(proposal.id)


def test_search_returns_matching_entity(setup_workbench):
    catalog, _ = setup_workbench

    results = catalog.search("customer records")

    assert results
    assert results[0]["id"] == "customer"

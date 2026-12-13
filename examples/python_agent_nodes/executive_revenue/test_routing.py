import json
import re

import pytest
import requests
import responses
from hanzo_agents import Agent

from main import register_routing


API = "https://base.example.test/v1"
COMPANY = "company00000001"
COMPANIES = f"{API}/collections/companies/records"
TASKS = f"{API}/collections/tasks/records"


@pytest.fixture
def route():
    agent = Agent("executive-revenue", auto_register=False, enable_did=False)
    with requests.Session() as crm:
        yield register_routing(agent, crm, API, {"CEO": "alice", "CTO": "bob"})


@responses.activate
def test_two_executives_share_a_task_and_replay_preserves_manual_changes(route):
    responses.get(f"{COMPANIES}/{COMPANY}", json={"id": COMPANY})
    responses.add_callback(
        responses.POST, TASKS, callback=lambda req: (200, {}, req.body),
        content_type="application/json",
    )
    first = route(COMPANY, "warm_intro")
    payload = json.loads(responses.calls[1].request.body)
    assert payload["companies"] == [COMPANY]
    assert first["created"] and first["assignee"] == "alice"

    responses.post(TASKS, status=400, json={"data": {"id": {"code": "validation_not_unique"}}})
    responses.get(f"{TASKS}/{first['task_id']}", json={**payload, "assignee": "carol", "status": "done"})
    second = route(COMPANY, "technical_diligence")
    assert second == {**first, "created": False, "assignee": "carol", "status": "done"}
    assert json.loads(responses.calls[3].request.body)["id"] == first["task_id"]


@responses.activate
def test_denied_company_access_never_creates_a_task(route):
    responses.get(f"{COMPANIES}/{COMPANY}", status=403)
    with pytest.raises(requests.HTTPError) as denied:
        route(COMPANY, "warm_intro")
    assert denied.value.response.status_code == 403
    assert len(responses.calls) == 1


@pytest.mark.parametrize("status,error", [(403, {}), (400, {"assignee": {"code": "validation_invalid"}})])
@responses.activate
def test_denied_or_invalid_task_write_is_not_a_replay(route, status, error):
    responses.get(f"{COMPANIES}/{COMPANY}", json={"id": COMPANY})
    responses.post(TASKS, status=status, json={"data": error})
    with pytest.raises(requests.HTTPError) as refused:
        route(COMPANY, "technical_diligence")
    assert refused.value.response.status_code == status
    assert len(responses.calls) == 2


@responses.activate
def test_conflicting_task_for_another_account_is_rejected(route):
    responses.get(f"{COMPANIES}/{COMPANY}", json={"id": COMPANY})
    responses.post(TASKS, status=400, json={"data": {"id": {"code": "validation_not_unique"}}})

    def unrelated_task(request):
        record = {"id": request.url.rsplit("/", 1)[-1], "companies": ["anothercompany"]}
        return 200, {}, json.dumps(record)

    responses.add_callback(
        responses.GET, re.compile(TASKS + "/[a-f0-9]+$"),
        callback=unrelated_task, content_type="application/json",
    )
    with pytest.raises(ValueError, match="does not match"):
        route(COMPANY, "warm_intro")


@pytest.mark.parametrize("company,mandate", [
    ("", "warm_intro"), ("not/a/record", "warm_intro"), (COMPANY, "other"), (COMPANY, "market_partnerships"),
])
@responses.activate
def test_invalid_or_unconfigured_route_never_reaches_crm(route, company, mandate):
    with pytest.raises(ValueError):
        route(company, mandate)
    assert not responses.calls

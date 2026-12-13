"""Optional integration test against an explicitly configured disposable Base CRM."""
from concurrent.futures import ThreadPoolExecutor
import os
from threading import Barrier

import pytest
import requests
from hanzo_agents import Agent

from main import register_routing


@pytest.mark.skipif(not os.getenv("CRM_TEST_API_URL"), reason="requires a disposable Hanzo Base CRM")
def test_racing_executives_share_one_persisted_task():
    api = os.environ["CRM_TEST_API_URL"].rstrip("/")
    recipients = {r: os.environ[f"CRM_TEST_{r}_ASSIGNEE"] for r in ("CEO", "CTO")}
    barrier = Barrier(2)
    with requests.Session() as setup:
        setup.headers["Authorization"] = f"Bearer {os.environ['CRM_TEST_CEO_TOKEN']}"
        companies = f"{api}/collections/companies/records"
        company = setup.post(companies, json={"name": "Routing integration fixture"}, timeout=10)
        company.raise_for_status()
        company_id = company.json()["id"]
        tasks = f"{api}/collections/tasks/records"

        def call(role, mandate, synchronize=False):
            with requests.Session() as crm:
                crm.headers["Authorization"] = f"Bearer {os.environ[f'CRM_TEST_{role}_TOKEN']}"
                agent = Agent("executive-revenue", auto_register=False, enable_did=False)
                route = register_routing(agent, crm, api, recipients)
                if synchronize:
                    barrier.wait(timeout=10)
                return route(company_id, mandate)

        try:
            with ThreadPoolExecutor(max_workers=2) as pool:
                first = pool.submit(call, "CEO", "warm_intro", True)
                second = pool.submit(call, "CTO", "technical_diligence", True)
                claims = [first.result(), second.result()]
            assert sum(result["created"] for result in claims) == 1
            winner = next(result for result in claims if result["created"])
            assert winner["assignee"] in recipients.values()
            replay = call("CTO", "technical_diligence")
            assert replay == {**winner, "created": False}
            for claim in claims:
                assert claim == {**winner, "created": claim["created"]}
            listing = setup.get(tasks, params={"filter": f'companies.id ?= "{company_id}"'}, timeout=10)
            listing.raise_for_status()
            assert [r["id"] for r in listing.json()["items"]] == [winner["task_id"]]
        finally:
            # Only remove records related to the company created by this test.
            listing = setup.get(tasks, params={"filter": f'companies.id ?= "{company_id}"'}, timeout=10)
            listing.raise_for_status()
            for task in listing.json()["items"]:
                if task["companies"] == [company_id]:
                    setup.delete(f"{tasks}/{task['id']}", timeout=10).raise_for_status()
            setup.delete(f"{companies}/{company_id}", timeout=10).raise_for_status()

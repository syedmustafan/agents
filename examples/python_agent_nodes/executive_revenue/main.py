"""Route an existing CRM company to one executive review task."""

import argparse
import hashlib
import json
import os
import re
from typing import Mapping

import requests
from hanzo_agents import Agent


MANDATES = {
    "warm_intro": "CEO",
    "technical_diligence": "CTO",
    "closing_collections": "CRO",
    "market_partnerships": "CSO",
}


def register_routing(agent: Agent, crm: requests.Session, api_url: str, recipients: Mapping[str, str]):
    """Register the skill for one authorized CRM session and its configured recipients."""
    collections = f"{api_url.rstrip('/')}/collections"

    @agent.skill(tags=["revenue", "routing"])
    def route_account(company_id: str, mandate: str) -> dict:
        if not re.fullmatch(r"[a-z0-9]+", company_id):
            raise ValueError("Expected a CRM company record ID")
        role = MANDATES.get(mandate)
        if role is None:
            raise ValueError("Unknown executive mandate")
        assignee = recipients.get(role)
        if not assignee:
            raise ValueError(f"No CRM assignee configured for {role}")

        # A shared company ID survives renames and distinguishes similarly named accounts.
        company = crm.get(f"{collections}/companies/records/{company_id}", timeout=10)
        company.raise_for_status()
        # Base's primary key arbitrates concurrent creates, including across worker restarts.
        key = f"executive-revenue-route\0{company_id}".encode()
        task_id = hashlib.sha256(key).hexdigest()[:15]
        tasks = f"{collections}/tasks/records"
        response = crm.post(
            tasks,
            json={
                "id": task_id,
                "title": f"{role} review: {mandate.replace('_', ' ')}",
                "companies": [company_id],
                "assignee": assignee,
                "status": "todo",
            },
            timeout=10,
        )
        created = response.status_code in (200, 201)
        if not created:
            # Resolve only an ID conflict. Permission and field errors must reach the caller.
            if response.status_code != 400:
                response.raise_for_status()
            error = response.json().get("data", {}).get("id", {}).get("code")
            if error not in ("validation_not_unique", "validation_pk_invalid"):
                response.raise_for_status()
            response = crm.get(f"{tasks}/{task_id}", timeout=10)
            response.raise_for_status()
        task = response.json()
        if task["id"] != task_id or task["companies"] != [company_id]:
            raise ValueError("Existing routing task does not match this company")
        return {
            "company_id": company_id,
            "task_id": task_id,
            "created": created,
            "assignee": task["assignee"],
            "title": task["title"],
            "status": task["status"],
        }

    return route_account


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("company_id")
    parser.add_argument("mandate", choices=MANDATES)
    args = parser.parse_args()
    recipients = {role: os.getenv(f"REVENUE_{role}_ASSIGNEE", "") for role in MANDATES.values()}
    agent = Agent("executive-revenue", auto_register=False, enable_did=False)
    with requests.Session() as crm:
        crm.headers["Authorization"] = f"Bearer {os.environ['CRM_TOKEN']}"
        route_account = register_routing(agent, crm, os.environ["CRM_API_URL"], recipients)
        print(json.dumps(route_account(args.company_id, args.mandate)))


if __name__ == "__main__":
    main()

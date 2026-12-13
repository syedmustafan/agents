# Executive account routing

This Python SDK skill implements the shared account-routing step in [Agents #132](https://github.com/hanzoai/agents/issues/132). Given an existing CRM company ID and an executive mandate, it opens one review task in that organization's Hanzo Base CRM. The first successful request sets the assignee. Later calls return the stored task, including any subsequent handoff or completion. The company record is never rewritten. Resolving new leads to an existing company is a separate intake step.

| Mandate | Recipient |
| --- | --- |
| `warm_intro` | CEO |
| `technical_diligence` | CTO |
| `closing_collections` | CRO |
| `market_partnerships` | CSO |

## Run locally

Install the repo's Python SDK and set `CRM_API_URL` to the trusted Base API for the organization (standalone Base uses `/v1`, hosted Cloud uses `/v1/base`). The CRM module must already be installed. Supply `CRM_TOKEN` through the environment using the calling user's authorized session. Configure `REVENUE_CEO_ASSIGNEE`, `REVENUE_CTO_ASSIGNEE`, `REVENUE_CRO_ASSIGNEE`, or `REVENUE_CSO_ASSIGNEE` with that recipient's CRM identity once they have opted in. An unconfigured mandate is refused.

From the repository root, using the same company ID for both invocations:

```sh
python examples/python_agent_nodes/executive_revenue/main.py "$COMPANY_ID" warm_intro
python examples/python_agent_nodes/executive_revenue/main.py "$COMPANY_ID" technical_diligence
```

Each invocation starts a fresh agent process. The skill creates the CRM task with a stable record ID derived from the company ID. Base arbitrates concurrent inserts through its primary key. On a duplicate-ID response the skill reads the existing task, verifies its company, and returns its current assignee and status. Each organization uses its own Base. The CLI records a review task locally or in the configured CRM and sends no outreach.

Run the example tests with the SDK's development dependencies:

```sh
python -m pytest examples/python_agent_nodes/executive_revenue/test_routing.py
```

For the live concurrency test, point `CRM_TEST_API_URL` at a disposable Base CRM. Set `CRM_TEST_CEO_TOKEN`, `CRM_TEST_CTO_TOKEN`, `CRM_TEST_CEO_ASSIGNEE` and `CRM_TEST_CTO_ASSIGNEE` for two test users. Run `python -m pytest examples/python_agent_nodes/executive_revenue/test_live_routing.py`. It creates a fresh company, races two authenticated clients, reads back the winning task from a fresh agent, and cleans up its fixtures.

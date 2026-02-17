"""FastAPI entrypoint that exposes the Self-Discover agent via Agno AgentOS.

Run with:
    uvicorn medical_agent.server:app --host 0.0.0.0 --port 8000

The AgentOS instance wraps the agents defined in ``medical_agent.agents.self_discover``
so the full self-discover workflow is available through the AgentOS REST and
WebSocket APIs described in the Agno documentation.
"""

from agno.os import AgentOS

from medical_agent.agents.self_discover import (
    self_discover_agent,
    self_discover_step_agent,
)

from fastapi.middleware.cors import CORSMiddleware


# Instantiate AgentOS with both the planner/synthesizer agent and the step executor.
# Registering the step executor alongside the main agent allows AgentOS to orchestrate
# the full Select→Adapt→Implement workflow when invoked through the API.
agent_os = AgentOS(
    id="self-discover-os",
    name="Self-Discover Medical Agent OS",
    description="AgentOS server hosting the medical self-discover research workflow.",
    version="0.1.0",
    agents=[self_discover_agent, self_discover_step_agent],
    enable_mcp_server=False,
)

# Expose the FastAPI application so it can be served by Uvicorn or any ASGI server.
app = agent_os.get_app()

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://3.231.93.111:3000",
        "http://localhost:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("medical_agent.server:app", host="0.0.0.0", port=8000)

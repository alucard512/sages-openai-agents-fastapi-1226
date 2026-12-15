#!/usr/bin/env python3

import asyncio

import pytest
from agents import RunContextWrapper
from mcp.server import MCPServer

from rbac import Actor
from shop_agents.agents import COMMON_TOOLS_STAFF
from shop_agents.tools import (
    COMMON_TOOLS, create_claim, get_claim_status, get_order, get_tracking, get_user_claims, get_user_orders, search_rules,
)
from shop_agents.tools_staff import STAFF_TOOLS
from shop_mcp.rules import TOOL_RULES, allowed

# Narzędzia MCP są ręcznie napisanymi odpowiednikami narzędzi agentów (Q4) - ten test pilnuje, żeby się nie rozjechały.
AGENT_TOOLS = {
    t.name: t
    for t in [get_user_orders, get_order, get_tracking, search_rules, get_user_claims, get_claim_status, create_claim,
              *COMMON_TOOLS, *STAFF_TOOLS]
}
AGENT_ONLY = {"remember_order", "remember_claim", "remember_issue", "remember_note"}  # fakty z czatu: bez sensu w MCP
MCP_ONLY = {"ask_assistant", "check_policy_rules"}  # agenci jako narzędzia


@pytest.fixture
def mcp_tools(server) -> dict:
    tools = asyncio.run(MCPServer.list_tools(server))  # lista bez filtra roli
    return {t.name: t for t in tools}


def test_te_same_nazwy_i_parametry(mcp_tools):
    assert set(mcp_tools) - MCP_ONLY == set(AGENT_TOOLS) - AGENT_ONLY
    for name, tool in mcp_tools.items():
        if name in MCP_ONLY:
            continue
        agent_params = set(AGENT_TOOLS[name].params_json_schema.get("properties", {}))
        assert set(tool.input_schema.get("properties", {})) == agent_params, name


def test_wszystkie_narzedzia_maja_regule_widocznosci(mcp_tools):
    assert set(mcp_tools) == set(TOOL_RULES)


@pytest.mark.parametrize("user_id", [1, 2, 101])
def test_widocznosc_jak_w_agentach(mcp_tools, make_ctx, user_id):
    app = make_ctx(user_id)
    ctx = RunContextWrapper(app)
    agent_visible = {
        n for n, t in AGENT_TOOLS.items()
        if (t.is_enabled(ctx, None) if callable(t.is_enabled) else t.is_enabled)
    } - AGENT_ONLY
    if app.actor.role == "employee":  # agent staff nie ma search_my_chats (ma search_chats)
        agent_visible &= {t.name for t in [*STAFF_TOOLS, *COMMON_TOOLS_STAFF]}
    actor = Actor(app.user["user_id"], app.user["role"])
    mcp_visible = {n for n in mcp_tools if allowed(TOOL_RULES.get(n), actor)} - MCP_ONLY
    if app.actor.role == "employee":
        mcp_visible -= {"search_rules"}  # w MCP zasady sklepu są dostępne dla każdej roli (agent staff ich nie ma)
    assert mcp_visible == agent_visible

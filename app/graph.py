import os
import asyncio
from google import genai
from google.genai import types
from typing import TypedDict, List
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.sqlite import SqliteSaver
import sqlite3
from app.mcp_bridge import MCPClientManager

# Configure Vertex AI via the unified Google Gen AI SDK
from dotenv import load_dotenv
load_dotenv()

client = genai.Client(
    vertexai=True,
    project=os.environ["GOOGLE_CLOUD_PROJECT"],
    location=os.environ.get("GOOGLE_CLOUD_LOCATION", "us-central1"),
)

# --- RETRY HELPER ---
MAX_RETRIES = 3

async def _retry_with_backoff(coro_fn, agent_name="Agent"):
    """
    Retries an async callable with exponential backoff on rate-limit (429) errors.
    coro_fn must be a zero-arg callable that returns a coroutine (called fresh each retry).
    """
    for attempt in range(MAX_RETRIES):
        try:
            return await coro_fn()
        except Exception as e:
            error_str = str(e).lower()
            # Catch 429 / ResourceExhausted / rate limit errors
            if "429" in error_str or "resource" in error_str or "rate" in error_str:
                wait = 2 ** (attempt + 1)  # 2, 4, 8 seconds
                print(f"WARNING: {agent_name} hit rate limit (attempt {attempt+1}/{MAX_RETRIES}). Retrying in {wait}s...")
                await asyncio.sleep(wait)
            else:
                raise  # Non-rate-limit error, propagate immediately
    # Final attempt — let any exception propagate
    return await coro_fn()


class ComplianceState(TypedDict):
    old_text: str
    new_text: str
    diff_analysis: str
    audit_findings: str
    final_output: str

class PolicySyncGraph:
    def __init__(self, mcp_manager: MCPClientManager):
        self.mcp = mcp_manager
        
        # --- MODEL SELECTION ---
        # gemini-2.5-pro    = 2 RPM (Too slow, causes 429 error)
        # gemini-2.5-flash  = 10 RPM (Perfect for this project)
        self.model_name = "gemini-2.5-flash" 

    # --- AGENT A: MONITOR ---
    async def agent_monitor(self, state: ComplianceState):
        # Create an async chat session with tools via Vertex AI
        chat = client.aio.chats.create(
            model=self.model_name,
            config=types.GenerateContentConfig(
                tools=[self.mcp.tool_semantic_diff],
                system_instruction="You are a Legal Analyst. Use 'tool_semantic_diff' to compare texts. Summarize precise changes.",
            ),
        )
        
        async def _call():
            return await chat.send_message(
                f"Compare these texts:\nOLD: {state['old_text']}\nNEW: {state['new_text']}"
            )
        
        response = await _retry_with_backoff(_call, "Agent A (Monitor)")
        return {"diff_analysis": response.text}

    # --- AGENT B: AUDITOR ---
    async def agent_auditor(self, state: ComplianceState):
        # Small buffer to respect rate limits
        await asyncio.sleep(2) 
        
        chat = client.aio.chats.create(
            model=self.model_name,
            config=types.GenerateContentConfig(
                tools=[self.mcp.tool_query_db],
                system_instruction="You are a Risk Auditor. Based on changes, search SOPs using 'tool_query_db'. Identify compliance gaps.",
            ),
        )
        
        async def _call():
            return await chat.send_message(
                f"Here are the changes: {state['diff_analysis']}. \n"
                f"Check internal database for affected SOPs."
                f"CRITICAL: If the search tool returns 'No relevant internal SOPs found', "
                f"state clearly that 'No internal policy currently exists for this topic' "
                f"and mark the Risk as 'UNCERTAIN / NEW REQUIREMENT'."
            )
        
        response = await _retry_with_backoff(_call, "Agent B (Auditor)")
        return {"audit_findings": response.text}

    # --- AGENT C: DRAFTER ---
    async def agent_drafter(self, state: ComplianceState):
        # Use Pro model for better writing capability
        chat = client.aio.chats.create(
            model="gemini-2.5-pro",
            config=types.GenerateContentConfig(
                tools=[self.mcp.tool_save_draft],
                system_instruction="You are a Senior Technical Writer for a regulated industry. You value precision, structure, and formality.",
            ),
        )
        
        # DYNAMIC PROMPT — infers domain/topic from actual audit findings
        prompt = f"""
        Regulatory Changes Detected: {state['diff_analysis']}
        Audit Findings: {state['audit_findings']}

        TASK: Generate a remediation package based on the audit findings above.
        You MUST output the content in two distinct sections separated by the delimiter "---SECTION_BREAK---".

        SECTION 1: THE EMAIL
        Write a formal notification email to the relevant manager.
        - Subject: URGENT: Regulatory Update Required — [infer topic from findings]
        - Summarize what changed, what the compliance gap is, and what action is needed.
        - Tone: Professional, Direct.

        ---SECTION_BREAK---

        SECTION 2: THE REVISED SOP DOCUMENT
        Write a FULL Standard Operating Procedure (SOP) amendment addressing the changes found.
        Infer the appropriate SOP ID and title from the audit findings.
        Use this structure:

        **[SOP-ID]: [Descriptive Title Based on Topic]**

        **1.0 PURPOSE**
        [State the purpose — derived from the regulatory change detected]

        **2.0 SCOPE**
        [Define who and what this applies to]

        **3.0 RESPONSIBILITIES**
        [Define roles relevant to this domain]

        **4.0 PROCEDURE**
        4.1 [Primary requirement — state the NEW values/limits explicitly, note what they supersede]
        4.2 Monitoring Schedule
        [Define appropriate monitoring frequency]

        **5.0 NON-COMPLIANCE PROTOCOL**
        [Define escalation steps if the new requirements are violated]

        **6.0 APPROVALS**
        [Placeholders for signatures]

        Fill each section with REAL, ACTIONABLE content specific to the audit findings.
        Do NOT use generic placeholder text.

        After generating the full content, use the 'tool_save_draft' tool to save it
        with a descriptive filename based on the topic (e.g., 'mercury_discharge_update.md').
        """
        
        async def _call():
            return await chat.send_message(prompt)
        
        response = await _retry_with_backoff(_call, "Agent C (Drafter)")
        return {"final_output": response.text}

    def compile(self, checkpointer=None):
        workflow = StateGraph(ComplianceState)
        
        workflow.add_node("Monitor", self.agent_monitor)
        workflow.add_node("Auditor", self.agent_auditor)
        workflow.add_node("Drafter", self.agent_drafter)
        
        workflow.set_entry_point("Monitor")
        workflow.add_edge("Monitor", "Auditor")
        workflow.add_edge("Auditor", "Drafter")
        workflow.add_edge("Drafter", END)
        
        # We now pass the checkpointer in, instead of creating it here
        return workflow.compile(checkpointer=checkpointer)
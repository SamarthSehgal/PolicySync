import os
import sys
import asyncio
import nest_asyncio
from contextlib import AsyncExitStack
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

# Patch asyncio to allow nested event loops (Critical for Streamlit + Google SDK)
nest_asyncio.apply()

class MCPClientManager:
    """
    Manages connections to multiple MCP servers and exposes 
    synchronous wrapper methods for Google Gemini.
    """
    def __init__(self):
        self.exit_stack = AsyncExitStack()
        self.sessions = {} # {server_name: session}

    async def connect(self):
        """Connects to both Analysis and Data servers."""
        base_path = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'servers'))
        
        server_configs = {
            "analysis": os.path.join(base_path, "analysis_server.py"),
            "data": os.path.join(base_path, "data_server.py")
        }

        for name, script_path in server_configs.items():
            if not os.path.exists(script_path):
                raise FileNotFoundError(f"Server script not found: {script_path}")

            params = StdioServerParameters(
                command=sys.executable, 
                args=[script_path],
                env=os.environ.copy()
            )
            
            read, write = await self.exit_stack.enter_async_context(stdio_client(params))
            session = await self.exit_stack.enter_async_context(ClientSession(read, write))
            
            await session.initialize()
            self.sessions[name] = session
            print(f"Connected to {name} MCP server")

    async def close(self):
        await self.exit_stack.aclose()

    # --- HELPER: Run Async Logic Synchronously ---
    def _run_sync(self, coro):
        """
        Helper to run async MCP calls inside the synchronous Google SDK wrapper.
        Uses a new event loop if one isn't running, or nest_asyncio if it is.
        """
        try:
            loop = asyncio.get_event_loop()
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            
        if loop.is_running():
            # If loop is running (e.g. inside Streamlit), this returns a Future
            # But Google SDK needs a VALUE. This is the tricky part.
            # We use nest_asyncio to allow re-entrant calls.
            return loop.run_until_complete(coro)
        else:
            return loop.run_until_complete(coro)

    # --- ADAPTER FUNCTIONS ---
    # Agent A, B, C call these via the Google Gen AI SDK
    
    async def tool_semantic_diff(self, text_a: str, text_b: str):
        """Wrapper for Analysis Server: semantic_diff"""
        result = await self.sessions["analysis"].call_tool("semantic_diff", arguments={"text_a": text_a, "text_b": text_b})
        return result.content[0].text

    async def tool_query_db(self, query: str):
        """Wrapper for Data Server: query_vector_store"""
        result = await self.sessions["data"].call_tool("query_vector_store", arguments={"query": query})
        return result.content[0].text

    async def tool_save_draft(self, filename: str, content: str):
        """Wrapper for Data Server: save_remediation_draft"""
        result = await self.sessions["data"].call_tool("save_remediation_draft", arguments={"filename": filename, "content": content})
        return result.content[0].text

    # --- WRAPPERS FOR AGENT D (ASYNC OK) ---
    # Agent D calls these manually via 'await', so they CAN be async.
    
    async def tool_generate_pdf(self, content: str, filename: str):
        result = await self.sessions["data"].call_tool(
            "generate_pdf_report", 
            arguments={"content": content, "filename": filename}
        )
        return result.content[0].text

    async def tool_send_email(self, recipient: str, subject: str, body: str):
        result = await self.sessions["data"].call_tool(
            "send_email_alert", 
            arguments={"recipient": recipient, "subject": subject, "body": body}
        )
        return result.content[0].text

    # --- SOP MANAGEMENT WRAPPERS (ASYNC — called from sidebar UI) ---

    async def tool_list_sops(self):
        """Lists all SOPs from the vector database."""
        result = await self.sessions["data"].call_tool("list_all_sops", arguments={})
        return result.content[0].text

    async def tool_add_sop(self, document: str):
        """Adds a new SOP document to the vector database."""
        result = await self.sessions["data"].call_tool("add_sop", arguments={"document": document})
        return result.content[0].text

    async def tool_delete_sop(self, doc_id: str):
        """Deletes an SOP from the vector database by ID."""
        result = await self.sessions["data"].call_tool("delete_sop", arguments={"doc_id": doc_id})
        return result.content[0].text

    # --- TOOL LIST GETTERS ---
    def get_tool_list_agent_a(self):
        return [self.tool_semantic_diff]

    def get_tool_list_agent_b(self):
        return [self.tool_query_db]

    def get_tool_list_agent_c(self):
        return [self.tool_save_draft]
    
    def get_tool_list_agent_d(self):
        return [self.tool_generate_pdf, self.tool_send_email]
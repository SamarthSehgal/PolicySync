import sys
import asyncio
import os
import json
import uuid
import time
import streamlit as st
from concurrent.futures import ThreadPoolExecutor
from dotenv import load_dotenv
from app.mcp_bridge import MCPClientManager
from app.graph import PolicySyncGraph
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

# --- CONFIGURATION ---
load_dotenv()
st.set_page_config(
    page_title="PolicySync: Autonomous Compliance",
    page_icon="🔄",
    layout="wide",
    initial_sidebar_state="expanded"
)

# --- SESSION STATE INITIALIZATION ---
if "audit_result" not in st.session_state:
    st.session_state.audit_result = None

def run_in_thread(coro):
    def target():
        new_loop = asyncio.new_event_loop()
        asyncio.set_event_loop(new_loop)
        try:
            return new_loop.run_until_complete(coro)
        finally:
            new_loop.run_until_complete(new_loop.shutdown_asyncgens())
            new_loop.close()

    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(target)
        return future.result()

# --- BACKEND LOGIC (AGENTS A, B, C) ---
async def _audit_logic(old_txt, new_txt):
    """Runs the Analysis Pipeline: Monitor -> Auditor -> Drafter"""
    mcp = MCPClientManager()
    await mcp.connect()
    
    # Persistent Memory (SQLite) allows resuming state if needed
    async with AsyncSqliteSaver.from_conn_string("agent_state.db") as checkpointer:
        try:
            regu_graph = PolicySyncGraph(mcp)
            app = regu_graph.compile(checkpointer=checkpointer)
            
            initial_state = {
                "old_text": old_txt,
                "new_text": new_txt,
                "diff_analysis": "",
                "audit_findings": "",
                "final_output": ""
            }
            
            # Unique thread ID per audit session — prevents overwriting previous checkpoints
            thread_id = uuid.uuid4().hex
            config = {"configurable": {"thread_id": thread_id}}
            return await app.ainvoke(initial_state, config=config)
        finally:
            await mcp.close()

# --- AGENT D LOGIC (CONTROLLER ACTIONS) ---
async def _action_logic(action_type, content, recipient=None):
    """Runs the Final Action Tools (Email or PDF Generation)"""
    mcp = MCPClientManager()
    await mcp.connect()
    try:
        if action_type == "EMAIL":
            return await mcp.tool_send_email(
                recipient=recipient or "manager@company.com", 
                subject="URGENT: Compliance Remediation Plan", 
                body=content 
            )
        elif action_type == "DOWNLOAD":
            return await mcp.tool_generate_pdf(
                content=content, 
                filename="Final_Remediation_Report.pdf"
            )
    finally:
        await mcp.close()

# --- SOP MANAGEMENT LOGIC ---
async def _sop_list():
    """Lists all SOPs from the vector database."""
    mcp = MCPClientManager()
    await mcp.connect()
    try:
        return await mcp.tool_list_sops()
    finally:
        await mcp.close()

async def _sop_add(document):
    """Adds a new SOP to the vector database."""
    mcp = MCPClientManager()
    await mcp.connect()
    try:
        return await mcp.tool_add_sop(document)
    finally:
        await mcp.close()

async def _sop_delete(doc_id):
    """Deletes an SOP from the vector database."""
    mcp = MCPClientManager()
    await mcp.connect()
    try:
        return await mcp.tool_delete_sop(doc_id)
    finally:
        await mcp.close()

# --- HELPER: READ REAL CONTENT ---
def get_report_content(default_content):
    """
    Reads the actual markdown file saved by Agent C.
    Checks all .md files in output_drafts and returns the most recent one.
    """
    try:
        drafts_dir = "output_drafts"
        if os.path.isdir(drafts_dir):
            md_files = [
                os.path.join(drafts_dir, f) 
                for f in os.listdir(drafts_dir) 
                if f.endswith(".md")
            ]
            if md_files:
                # Get the most recently modified markdown file
                latest = max(md_files, key=os.path.getmtime)
                with open(latest, "r", encoding="utf-8") as f:
                    return f.read()
    except Exception:
        pass
    return default_content

# ==========================================
#           SIDEBAR: SOP KNOWLEDGE BASE
# ==========================================
with st.sidebar:
    st.header("📚 SOP Knowledge Base")
    st.caption("Manage the internal SOPs that Agent B searches against.")
    
    # --- VIEW CURRENT SOPs ---
    with st.expander("📋 View Current SOPs", expanded=False):
        if st.button("🔄 Refresh List", key="refresh_sops"):
            try:
                raw = run_in_thread(_sop_list())
                data = json.loads(raw)
                st.session_state.sop_list = data
            except Exception as e:
                st.error(f"Failed to load SOPs: {e}")
        
        if "sop_list" in st.session_state and st.session_state.sop_list:
            data = st.session_state.sop_list
            st.metric("Total SOPs", data.get("count", 0))
            for sop in data.get("sops", []):
                with st.container():
                    st.markdown(f"**`{sop['id']}`**")
                    st.caption(sop['text'][:120] + ("..." if len(sop['text']) > 120 else ""))
                    if st.button(f"🗑️ Delete", key=f"del_{sop['id']}"):
                        try:
                            result = run_in_thread(_sop_delete(sop['id']))
                            result_data = json.loads(result)
                            if result_data.get("status") == "success":
                                st.success(f"Deleted {sop['id']}")
                                # Refresh list
                                raw = run_in_thread(_sop_list())
                                st.session_state.sop_list = json.loads(raw)
                                st.rerun()
                            else:
                                st.error(result_data.get("message", "Delete failed"))
                        except Exception as e:
                            st.error(f"Error: {e}")
                    st.divider()
    
    # --- ADD NEW SOP ---
    st.subheader("➕ Add Custom SOP")
    new_sop_text = st.text_area(
        "Enter SOP text",
        "",
        height=100,
        placeholder="e.g., SOP-SAFETY-12: All chemical storage areas must maintain temperature below 25°C...",
        key="new_sop_input"
    )
    if st.button("Add SOP", key="add_sop_btn", use_container_width=True):
        if new_sop_text.strip():
            try:
                result = run_in_thread(_sop_add(new_sop_text.strip()))
                result_data = json.loads(result)
                if result_data.get("status") == "success":
                    st.success(f"✅ Added! ID: {result_data.get('id')}")
                    # Refresh the list if it was loaded
                    if "sop_list" in st.session_state:
                        raw = run_in_thread(_sop_list())
                        st.session_state.sop_list = json.loads(raw)
                else:
                    st.error(result_data.get("message", "Add failed"))
            except Exception as e:
                st.error(f"Error: {e}")
        else:
            st.warning("Please enter SOP text first.")
    
    # --- UPLOAD TXT FILE ---
    st.subheader("📄 Upload SOPs from File")
    uploaded_file = st.file_uploader(
        "Upload a .txt file (one SOP per line)",
        type=["txt"],
        key="sop_file_upload"
    )
    if uploaded_file is not None:
        if st.button("📥 Import SOPs", key="import_sops_btn", use_container_width=True):
            content = uploaded_file.read().decode("utf-8")
            lines = [line.strip() for line in content.split("\n") if line.strip()]
            added = 0
            for line in lines:
                try:
                    result = run_in_thread(_sop_add(line))
                    result_data = json.loads(result)
                    if result_data.get("status") == "success":
                        added += 1
                except Exception:
                    pass
            st.success(f"✅ Imported {added}/{len(lines)} SOPs")
            # Refresh
            if "sop_list" in st.session_state:
                raw = run_in_thread(_sop_list())
                st.session_state.sop_list = json.loads(raw)

# ==========================================
#               MAIN CONTENT
# ==========================================

# Header
st.title("🔄 PolicySync: Autonomous Compliance Agent")
st.caption(" Powered by Gemini")

# Input Section
with st.container():
    col1, col2 = st.columns(2)
    with col1:
        st.subheader("1. Old Regulation")
        old_input = st.text_area(
            "Paste baseline regulation text", 
            "",
            height=150,
            placeholder="e.g., Section 4: Mercury discharge limit is 10ppm.\ne.g., Article 12: Data retention period is 5 years.",
            key="old_reg_input",
        )
    with col2:
        st.subheader("2. New Regulation")
        new_input = st.text_area(
            "Paste new/amended regulation text", 
            "",
            height=150,
            placeholder="e.g., Section 4: Mercury discharge limit is 5ppm.\ne.g., Article 12: Data retention period is 3 years.",
            key="new_reg_input",
        )

# Email recipient (configurable)
email_recipient = st.text_input(
    "📧 Email Recipient (for Agent D notifications)",
    placeholder="manager@company.com",
    key="email_recipient_input"
)

# Input validation
inputs_ready = old_input.strip() != "" and new_input.strip() != ""

# Action Button
if st.button("🚀 Start Compliance Audit Loop", use_container_width=False, disabled=not inputs_ready):
    st.session_state.audit_result = None # Clear old results
    
    with st.status("🤖 Agent Swarm Active...", expanded=True) as status:
        st.write("🔹 **Agent A (Monitor):** Initializing semantic diff...")
        
        # RUN THE BACKEND (Thread Isolated)
        result = asyncio.run(_audit_logic(old_input, new_input))
        st.write("✅ **Agent A:** Changes Detected.")
        
        st.write("🔹 **Agent B (Auditor):** Querying Vector DB for SOPs...")
        time.sleep(0.5) # UI pacing
        st.write("✅ **Agent B:** Risk Assessment Complete.")
        
        st.write("🔹 **Agent C (Drafter):** Drafting remediation plan...")
        st.session_state.audit_result = result
        
        status.update(label="✅ Analysis Complete! Waiting for Human Controller.", state="complete", expanded=False)

if not inputs_ready:
    st.info("👆 Paste both the old and new regulation text above to begin the audit.")

# --- RESULTS DISPLAY ---
if st.session_state.audit_result:
    res = st.session_state.audit_result
    
    st.divider()
    st.markdown("### 📊 Audit Results")
    
    # Agent A Findings
    with st.expander("🔍 Agent A: Regulatory Changes Detected", expanded=False):
        st.info("Tool Used: `semantic_diff` (Analysis Server)")
        st.markdown(res.get('diff_analysis', 'No changes found.'))

    # Agent B Findings
    with st.expander("🚨 Agent B: Internal Risk Assessment", expanded=False):
        st.warning("Tool Used: `query_vector_store` (Data Server / ChromaDB)")
        st.markdown(res.get('audit_findings', 'No risks identified.'))

    # Agent C Drafts
    st.subheader("📝 Agent C: Remediation Drafts")
    
    # Retrieve the REAL content from disk
    full_content = get_report_content(res.get('final_output', ''))
    
    # Simple split for UI display (Email vs SOP)
    email_part = "See Full Report."
    sop_part = full_content
    if "---SECTION_BREAK---" in full_content:
        parts = full_content.split("---SECTION_BREAK---")
        email_part = parts[0].strip()
        sop_part = parts[1].strip()
    elif "Subject:" in full_content:
        parts = full_content.split("---")
        if len(parts) > 1:
            email_part = parts[0].strip()
            sop_part = parts[1].strip()
    
    tab_sop, tab_email, tab_raw = st.tabs(["📄 Revised SOP", "📧 Notification Email", "💾 Raw Markdown"])
    
    with tab_sop:
        st.success("Tool Used: `save_remediation_draft` (Data Server)")
        st.markdown(sop_part)
    
    with tab_email:
        st.info(f"Drafted for: {email_recipient}")
        st.text_area("Email Body Preview", email_part, height=300)
    
    with tab_raw:
        st.code(full_content, language="markdown")

    # --- AGENT D: HUMAN CONTROLLER ---
    st.divider()
    st.markdown("### 🛑 Agent D: Human-in-the-Loop Controller")
    st.info("Workflow paused. Waiting for human approval.")
    
    col_ctrl_1, col_ctrl_2 = st.columns([1,1])
    
    # OPTION 1: EMAIL
    with col_ctrl_1:
        if st.button("✅ Approve & Email Team", use_container_width=True):
            with st.spinner("Agent D is connecting to SMTP Server..."):
                # Run action in isolated thread — use configurable recipient
                status = run_in_thread(_action_logic("EMAIL", full_content, recipient=email_recipient))
                st.toast(status, icon="📧")
                st.success(f"Action Log: {status}")
                st.balloons()
    
    # OPTION 2: DOWNLOAD
    with col_ctrl_2:
        if st.button("📂 Generate Formal PDF", use_container_width=True):
            with st.spinner("Agent D is rendering PDF..."):
                # Run action in isolated thread
                pdf_path = run_in_thread(_action_logic("DOWNLOAD", full_content))
                
                if os.path.exists(pdf_path):
                    st.toast("PDF Generated Successfully!", icon="📄")
                    with open(pdf_path, "rb") as f:
                        st.download_button(
                            label="⬇️ Click here to Download Report",
                            data=f,
                            file_name="PolicySync_Report.pdf",
                            mime="application/pdf",
                            use_container_width=True
                        )
                else:
                    st.error(f"PDF generation failed. Expected at: {pdf_path}")
# PolicySync: Autonomous Compliance Agent

PolicySync is an intelligent, multi-agent compliance auditing system powered by Google's Vertex AI (Gemini), LangGraph, and the Model Context Protocol (MCP). It automates the process of comparing regulatory updates, auditing internal Standard Operating Procedures (SOPs), and drafting remediation packages.

## Architecture
The system operates as an agent swarm, orchestrated by LangGraph:
- **Agent A (Monitor)**: Uses the `semantic_diff` MCP tool to analyze the differences between old and new regulatory text.
- **Agent B (Auditor)**: Queries an internal ChromaDB vector store (via MCP) to identify SOPs affected by the regulatory changes.
- **Agent C (Drafter)**: Drafts a complete remediation package, including an email alert and a revised SOP amendment, and saves it to disk.
- **Agent D (Human Controller)**: A human-in-the-loop Streamlit interface that reviews the drafted package and can trigger tools to send an email (via SMTP) or generate a formal PDF report.

## Prerequisites
- Python 3.9+
- Google Cloud Project with Vertex AI API enabled.
- [Google Cloud CLI (`gcloud`)](https://cloud.google.com/sdk/docs/install) installed and authenticated.

## Installation

1. **Clone the repository:**
   ```bash
   git clone https://github.com/your-username/PolicySync.git
   cd PolicySync
   ```

2. **Set up a Virtual Environment:**
   ```bash
   python -m venv venv
   # On Windows:
   venv\Scripts\activate
   # On macOS/Linux:
   source venv/bin/activate
   ```

3. **Install Dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Environment Variables:**
   Copy the `.env.example` file to `.env` and fill in your credentials:
   ```bash
   cp .env.example .env
   ```
   *Note: Ensure your Google Cloud SDK is authenticated locally by running `gcloud auth application-default login`.*

## Usage

Start the Streamlit application:
```bash
streamlit run main.py
```

1. Expand the **SOP Knowledge Base** sidebar to add or upload your internal compliance policies.
2. Paste the **Old Regulation** and **New Regulation** text into the main interface.
3. Click **Start Compliance Audit Loop** to trigger the agent swarm.
4. Review the generated remediation drafts.
5. Provide a recipient email address and click **Approve & Email Team** or **Generate Formal PDF**.

## Project Structure
- `main.py`: Streamlit frontend and asynchronous execution loop.
- `app/graph.py`: LangGraph state machine orchestrating Gemini 2.5 agents.
- `app/mcp_bridge.py`: Manages subprocess connections to FastMCP servers.
- `servers/analysis_server.py`: FastMCP server providing semantic diff tools.
- `servers/data_server.py`: FastMCP server providing ChromaDB, SMTP email, and FPDF generation tools.

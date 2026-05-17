import os
import re
import json
import uuid
import chromadb
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.application import MIMEApplication
from fpdf import FPDF
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("PolicySync-Data")

# --- DATABASE SETUP (Keep existing code) ---
chroma_client = chromadb.PersistentClient(path="./chroma_storage")
collection = chroma_client.get_or_create_collection("internal_sops")

def _seed_db_if_empty():
    # Only seed if empty to prevent duplicates
    if collection.count() == 0:
        print("Seeding Database with comprehensive SOPs...")
        documents = [
            # Environmental
            "SOP-CHEM-09: Mercury discharge limits are set at 10ppm. Reporting required monthly.",
            "SOP-ENV-02: Wastewater pH levels must be maintained between 6.5 and 8.5.",
            "SOP-NOISE-04: Factory floor noise levels must not exceed 85dB over an 8-hour shift.",
            
            # Safety & PPE
            "SOP-SAFE-01: Personnel must wear Level 4 PPE when handling toxins.",
            "SOP-FIRE-03: Fire extinguishers must be inspected every 30 days. Clearance of 3 feet required.",
            "SOP-MACH-10: Emergency stop buttons must be tested weekly. Lockout/Tagout required for maintenance.",
            
            # IT & Data
            "SOP-DATA-05: Customer PII must be encrypted at rest (AES-256). Retention period is 5 years.",
            "SOP-SEC-01: Passwords must be rotated every 90 days. MFA is required for all remote access.",
            
            # HR & Labor
            "SOP-HR-20: Overtime pay is calculated at 1.5x for hours exceeding 40 per week.",
            "SOP-REMOTE-02: Employees must be online between 10:00 AM and 2:00 PM core hours."
        ]
        
        # Generate simple IDs
        ids = [f"doc_{i}" for i in range(len(documents))]
        
        collection.add(
            ids=ids,
            documents=documents
        )
        print(f"Seeded {len(documents)} documents.")

_seed_db_if_empty()

# --- EXISTING TOOLS (Keep these) ---
@mcp.tool()
def query_vector_store(query: str) -> str:
    """Searches internal SOPs for relevant compliance policies."""
    results = collection.query(query_texts=[query], n_results=2)
    docs = results.get('documents', [[]])[0]
    if not docs:
        return "No relevant internal SOPs found."
    return "\n---\n".join(docs)

@mcp.tool()
def save_remediation_draft(filename: str, content: str) -> str:
    """Saves the generated remediation plan to disk."""
    safe_path = os.path.join("output_drafts", filename)
    os.makedirs("output_drafts", exist_ok=True)
    with open(safe_path, "w", encoding="utf-8") as f:
        f.write(content)
    return f"Draft saved successfully to {safe_path}"

# --- SOP MANAGEMENT TOOLS ---
@mcp.tool()
def list_all_sops() -> str:
    """Lists all SOPs currently stored in the vector database with their IDs."""
    try:
        all_data = collection.get()
        if not all_data['ids']:
            return json.dumps({"count": 0, "sops": []})
        sops = []
        for doc_id, doc_text in zip(all_data['ids'], all_data['documents']):
            sops.append({"id": doc_id, "text": doc_text})
        return json.dumps({"count": len(sops), "sops": sops})
    except Exception as e:
        return json.dumps({"error": str(e)})

@mcp.tool()
def add_sop(document: str) -> str:
    """Adds a single SOP document to the vector database."""
    try:
        doc_id = f"custom_{uuid.uuid4().hex[:8]}"
        collection.add(ids=[doc_id], documents=[document])
        return json.dumps({"status": "success", "id": doc_id, "message": f"SOP added with ID: {doc_id}"})
    except Exception as e:
        return json.dumps({"status": "error", "message": str(e)})

@mcp.tool()
def delete_sop(doc_id: str) -> str:
    """Removes a specific SOP from the vector database by its ID."""
    try:
        collection.delete(ids=[doc_id])
        return json.dumps({"status": "success", "message": f"SOP '{doc_id}' deleted."})
    except Exception as e:
        return json.dumps({"status": "error", "message": str(e)})

# --- TOOLS FOR AGENT D  ---
class FormalPDF(FPDF):
    def header(self):
        self.set_font('Arial', 'B', 12)
        self.cell(0, 10, 'PolicySync Remediation Report', 0, 1, 'R')
        self.line(10, 20, 200, 20)
        self.ln(15)

    def footer(self):
        self.set_y(-15)
        self.set_font('Arial', 'I', 8)
        self.cell(0, 10, f'Page {self.page_no()}', 0, 0, 'C')

@mcp.tool()
def generate_pdf_report(content: str, filename: str) -> str:
    """Generates a Formal PDF with clear separation between Email and SOP."""
    
    # Ensure directory exists
    os.makedirs("output_drafts", exist_ok=True)
    safe_path = os.path.join("output_drafts", filename)
    
    pdf = FormalPDF()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=15)
    
    # Normalize content
    content = content.replace("---SECTION_BREAK---", "||SPLIT||")
    
    # If we detect our split marker, handle it intelligently
    if "||SPLIT||" in content:
        parts = content.split("||SPLIT||")
        email_text = parts[0].strip()
        sop_text = parts[1].strip()
        
        # PART 1: EMAIL PAGE
        pdf.set_font("Arial", "B", 14)
        pdf.cell(0, 10, "Part 1: Notification Email", ln=True)
        pdf.ln(5)
        pdf.set_font("Arial", "", 11)
        _write_markdown_to_pdf(pdf, email_text)
        
        # PART 2: SOP PAGE (New Page)
        pdf.add_page()
        pdf.set_font("Arial", "B", 14)
        pdf.cell(0, 10, "Part 2: Official SOP Amendment", ln=True)
        pdf.line(10, 25, 200, 25)
        pdf.ln(10)
        _write_markdown_to_pdf(pdf, sop_text)
        
    else:
        # Fallback if Agent C messes up the split
        _write_markdown_to_pdf(pdf, content)

    pdf.output(safe_path)
    return safe_path

def _sanitize_for_pdf(text):
    """Strips unsupported Unicode characters for FPDF (latin-1 based)."""
    # Replace common Unicode chars with ASCII equivalents
    replacements = {
        '\u2019': "'", '\u2018': "'", '\u201c': '"', '\u201d': '"',
        '\u2014': '--', '\u2013': '-', '\u2026': '...', '\u2022': '*',
        '\u00b7': '*', '\u2192': '->', '\u2190': '<-',
    }
    for char, replacement in replacements.items():
        text = text.replace(char, replacement)
    # Fallback: replace any remaining non-latin-1 chars with '?'
    return text.encode('latin-1', 'replace').decode('latin-1')

def _write_markdown_to_pdf(pdf, text):
    """Helper to parse markdown-like text into PDF calls."""
    for line in text.split('\n'):
        clean_line = _sanitize_for_pdf(line)
        stripped = clean_line.strip()
        
        # Detect major markdown headers: # Header or **X.0 TITLE**
        if stripped.startswith('# ') or re.match(r'^\*\*\d+\.0', stripped):
            pdf.set_font("Arial", "B", 12)
            pdf.ln(5)
            pdf.multi_cell(0, 6, stripped.replace('#', '').replace('*', '').strip())
            pdf.ln(2)
            pdf.set_font("Arial", "", 11)
        elif stripped.startswith('**') or "Subject:" in stripped:
            # Bold items (sub-headers, SOP IDs, etc.)
            pdf.set_font("Arial", "B", 11)
            pdf.multi_cell(0, 6, stripped.replace('*', '').strip())
            pdf.set_font("Arial", "", 11)
        else:
            # Normal text
            pdf.multi_cell(0, 6, clean_line)

@mcp.tool()
def send_email_alert(recipient: str, subject: str, body: str) -> str:
    """Sends email via Gmail. Requires EMAIL_USER/EMAIL_PASSWORD env vars."""
    sender = os.environ.get("EMAIL_USER")
    password = os.environ.get("EMAIL_PASSWORD")
    
    if not sender or not password:
        return "Error: Missing EMAIL_USER or EMAIL_PASSWORD environment variables."

    try:
        msg = MIMEMultipart()
        msg['From'] = sender
        msg['To'] = recipient
        msg['Subject'] = subject
        msg.attach(MIMEText(body, 'plain'))

        # Connect to Gmail
        with smtplib.SMTP_SSL('smtp.gmail.com', 465) as server:
            server.login(sender, password)
            server.send_message(msg)
        return "Email sent successfully."
    except Exception as e:
        return f"Failed to send email: {str(e)}"

if __name__ == "__main__":
    mcp.run()
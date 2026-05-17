import difflib
import re
from mcp.server.fastmcp import FastMCP

# Initialize "FastMCP" server
mcp = FastMCP("PolicySync-Analysis")

@mcp.tool()
def semantic_diff(text_a: str, text_b: str) -> str:
    """
    Computes semantic differences between two text blocks.
    Returns a ratio and a list of specific opcode changes.
    """
    matcher = difflib.SequenceMatcher(None, text_a.strip(), text_b.strip())
    ratio = matcher.ratio()
    
    # Get simplified diff
    changes = []
    for opcode, a0, a1, b0, b1 in matcher.get_opcodes():
        if opcode != 'equal':
            changes.append(f"{opcode}: '{text_a[a0:a1]}' -> '{text_b[b0:b1]}'")
            
    return f"Similarity Score: {ratio:.2f}\nDetailed Changes: {'; '.join(changes)}"

@mcp.tool()
def extract_section_id(text: str) -> str:
    """
    Extracts legal section headers (e.g., 'Section 4.1') from text using heuristics.
    """
    # Simplified logic for production example
    match = re.search(r"(Section\s+[\d\.]+|Article\s+\d+)", text, re.IGNORECASE)
    return match.group(1) if match else "UNKNOWN_SECTION"

if __name__ == "__main__":
    mcp.run()
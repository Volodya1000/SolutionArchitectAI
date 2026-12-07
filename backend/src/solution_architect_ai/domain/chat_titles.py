import re


def automatic_chat_title(content: str) -> str:
    """Use the first readable line without making a delayed model request."""
    line: str
    for line in content.splitlines():
        text: str = line.strip()
        if not text or re.fullmatch(r"[`~=-]{3,}.*", text):
            continue
        text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
        text = re.sub(r"!?\[([^\]]*)\]\[[^\]]*\]", r"\1", text)
        text = re.sub(r"^\s*(?:[>#*+\-]+\s*|\d+[.)]\s+)+", "", text)
        text = re.sub(r"[`*_~|]", "", text)
        text = " ".join(text.split())
        if text:
            return text[:79].rstrip() + "…" if len(text) > 80 else text
    return "Новый чат"

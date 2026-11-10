"""Builds grounded prompts for the support assistant within a token budget."""
from assistant.chunker import estimate_tokens

SYSTEM_PROMPT = "You are Acme's support assistant. Answer only from the context."


def build_prompt(question, context_chunks, token_budget=1000):
    """Return the prompt text, adding context chunks until the budget is reached."""
    if not question or not question.strip():
        raise ValueError("question is required")
    header = SYSTEM_PROMPT + "\n\n"
    footer = "\n\nQuestion: " + question.strip() + "\nAnswer:"
    used = estimate_tokens(header) + estimate_tokens(footer)
    if used > token_budget:
        raise ValueError("token budget too small for the question")
    parts = []
    for i, chunk in enumerate(context_chunks):
        cost = estimate_tokens(chunk) + 2
        if used + cost > token_budget:
            break
        parts.append("[" + str(i + 1) + "] " + chunk)
        used += cost
    if not parts:
        context = "Context: (none found)"
    else:
        context = "Context:\n" + "\n".join(parts)
    return header + context + footer


def truncate_answer(answer, max_chars=500):
    """Trim a model answer to max_chars at a word boundary, adding an ellipsis."""
    if answer is None:
        return ""
    if len(answer) <= max_chars:
        return answer
    cut = answer[:max_chars]
    if " " in cut:
        cut = cut[:cut.rfind(" ")]
    return cut + "..."

"""Split documents into overlapping chunks for retrieval-augmented generation."""


def chunk_text(text, max_words=120, overlap=20):
    """Split text into word chunks of at most max_words with the given overlap."""
    if max_words <= 0:
        raise ValueError("max_words must be positive")
    if overlap < 0 or overlap >= max_words:
        raise ValueError("overlap must be between 0 and max_words - 1")
    words = text.split()
    if not words:
        return []
    chunks = []
    step = max_words - overlap
    start = 0
    while start < len(words):
        chunks.append(" ".join(words[start:start + max_words]))
        if start + max_words >= len(words):
            break
        start += step
    return chunks


def estimate_tokens(text):
    """Rough token estimate: about 4 characters per token, at least 1 for non-empty text."""
    if not text:
        return 0
    return max(1, len(text) // 4)


def dedupe_chunks(chunks):
    """Remove chunks that are exact duplicates after whitespace normalisation, keeping order."""
    seen = set()
    result = []
    for c in chunks:
        key = " ".join(c.split()).lower()
        if key in seen:
            continue
        seen.add(key)
        result.append(c)
    return result

def last_words(words, max_length):
    kept = []
    for word in reversed(words):
        if len(" ".join([word] + kept)) > max_length:
            break
        kept.insert(0, word)
    return kept


def split_into_chunks(text, chunk_size, chunk_overlap):
    chunks = []
    current = []
    for word in text.split():
        if current and len(" ".join(current + [word])) > chunk_size:
            chunks.append(" ".join(current))
            current = last_words(current, chunk_overlap)
        current.append(word)
    if current:
        chunks.append(" ".join(current))
    return chunks

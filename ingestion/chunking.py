def split_into_chunks(text, chunk_size, chunk_overlap):
    words = text.split()
    chunks = []
    current = []
    for word in words:
        if current and len(" ".join(current + [word])) > chunk_size:
            chunks.append(" ".join(current))
            overlap = []
            while current and len(" ".join([current[-1]] + overlap)) <= chunk_overlap:
                overlap.insert(0, current.pop())
            current = overlap
        current.append(word)
    if current:
        chunks.append(" ".join(current))
    return chunks

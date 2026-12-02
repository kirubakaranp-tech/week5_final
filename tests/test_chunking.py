from ingestion.chunking import split_into_chunks


def test_short_text_is_one_chunk():
    assert split_into_chunks("Earned leave is 18 days a year.", 500, 50) == ["Earned leave is 18 days a year."]


def test_empty_text_gives_no_chunks():
    assert split_into_chunks("   ", 500, 50) == []


def test_chunks_respect_the_size_and_overlap():
    text = " ".join(f"word{number}" for number in range(300))
    chunks = split_into_chunks(text, 100, 20)
    assert len(chunks) > 1
    assert all(len(chunk) <= 100 for chunk in chunks)
    for first, second in zip(chunks, chunks[1:]):
        assert second.split()[0] in first.split()
    assert chunks[-1].split()[-1] == "word299"


def test_whitespace_is_normalized():
    assert split_into_chunks("one\n\ntwo   three", 500, 50) == ["one two three"]

from app.services.chunker import chunk_text
from app.services.textutil import sha256

DOC = ("# Pricing\n" + "\n\n".join(f"Plan {i}: the Gold membership costs Rs {i * 1000} per month and includes "
                                   f"full access to the gym floor and group classes. " * 3 for i in range(1, 14))
       + "\n\n## Timings\nOpen 6am to 10pm every day except Sunday when we close at 2pm.")


def test_splits_by_heading_and_respects_size():
    chunks = chunk_text(DOC, "Home")
    assert len(chunks) >= 3
    assert all(len(c.content) <= 2100 for c in chunks)
    assert chunks[-1].heading == "Pricing > Timings"
    assert chunks[-1].content.startswith("[Home — Pricing > Timings]")


def test_overlap_between_consecutive_chunks_in_same_section():
    chunks = [c for c in chunk_text(DOC, "Home") if c.heading == "Pricing"]
    assert len(chunks) >= 2
    tail = chunks[0].content[-120:].split()[-4:]
    assert " ".join(tail) in chunks[1].content


def test_hash_is_stable_and_changes_with_content():
    a = chunk_text("# A\nHello there, this is a reasonably long paragraph of text for testing.", "T")
    b = chunk_text("# A\nHello there, this is a reasonably long paragraph of text for testing.", "T")
    c = chunk_text("# A\nHello there, this paragraph of text has changed for the hashing test.", "T")
    assert sha256(a[0].content) == sha256(b[0].content) != sha256(c[0].content)


def test_tiny_fragments_are_dropped_and_giant_paragraph_is_split():
    assert chunk_text("# A\nok", "T") == []
    giant = "Word " * 3000
    chunks = chunk_text(giant, "Big")
    assert len(chunks) > 5 and all(len(c.content) <= 2100 for c in chunks)


def test_empty_text():
    assert chunk_text("", "x") == []

from app.replay.similarity_search import deterministic_embedding, cosine_similarity, lexical_similarity


def test_similarity_matching_for_canonical_intents():
    a = "analyze yield excursion for tool over time range"
    b = "analyze yield excursion for tool over time range"
    c = "summarize maintenance records for chamber"

    assert cosine_similarity(deterministic_embedding(a), deterministic_embedding(b)) > 0.99
    assert lexical_similarity(a, c) < 0.35

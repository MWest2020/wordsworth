# SPDX-License-Identifier: MIT
"""BM25 in process (change contextual-passages-and-rerank)."""
from wordsworth import lexical


def test_terms_fold_case_and_accents_and_drop_dutch_stopwords():
    assert lexical.terms("De Éénhoorn café's van het Rijk") == ["eenhoorn", "cafe", "s", "rijk"]


def test_matching_text_ranks_first_and_unmatched_text_is_left_out():
    pool = lexical.Pool(["het windpark en de natuurcompensatie",
                         "een kapvergunning voor een boom",
                         "windpark windpark windpark"])
    order = pool.ranked("windpark natuurcompensatie")
    assert order[0] == 0
    assert 1 not in order


def test_ngram_field_finds_a_word_inside_a_compound():
    pool = lexical.Pool(["de kostenonderbouwing van het project", "iets anders"])
    assert pool.ranked("kosten") == [0]


def test_ties_keep_pool_order_and_limit_cuts():
    pool = lexical.Pool(["boom", "boom", "boom"])
    assert pool.ranked("boom") == [0, 1, 2]
    assert pool.ranked("boom", limit=2) == [0, 1]


def test_empty_pool_and_stopword_query_give_nothing():
    assert lexical.Pool([]).ranked("boom") == []
    assert lexical.Pool(["de boom"]).ranked("de het een") == []

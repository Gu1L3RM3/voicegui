import re

import pytest

from voicegui.application.chunking import (
    CLAUSE_PAUSE_S,
    MAX_CHUNK_CHARS,
    PARAGRAPH_PAUSE_S,
    SENTENCE_PAUSE_S,
    chunk_text,
)


def texts(text, limit=MAX_CHUNK_CHARS):
    return [c.text for c in chunk_text(text, limit)]


def squash(text):
    return re.sub(r"\s+", "", text)


def test_limit_is_between_200_and_250():
    assert 200 <= MAX_CHUNK_CHARS <= 250


def test_short_text_is_one_chunk_without_pause():
    [chunk] = chunk_text("Olá, tudo bem? Eu estou ótimo.")
    assert chunk.text == "Olá, tudo bem? Eu estou ótimo."
    assert chunk.pause_after_s == 0


def test_sentences_are_packed_up_to_the_limit():
    assert texts("Um dois. Três quatro. Cinco seis.", 22) == ["Um dois. Três quatro.", "Cinco seis."]


def test_sentence_boundary_wins_over_clause_boundary():
    chunks = chunk_text("Primeira frase aqui. Segunda, com vírgula no meio dela.", 40)
    assert chunks[0].text == "Primeira frase aqui."
    assert chunks[0].pause_after_s == SENTENCE_PAUSE_S


def test_long_sentence_splits_on_clauses():
    chunks = chunk_text("Quando o sol nasceu, os pássaros cantaram; depois, todos saíram.", 40)
    assert [c.text for c in chunks] == ["Quando o sol nasceu,", "os pássaros cantaram; depois,", "todos saíram."]
    assert [c.pause_after_s for c in chunks] == [CLAUSE_PAUSE_S, CLAUSE_PAUSE_S, 0]


def test_long_clause_splits_on_words_without_pause():
    chunks = chunk_text("um dois três quatro cinco seis sete oito nove dez", 18)
    assert all(len(c.text) <= 18 for c in chunks)
    assert " ".join(c.text for c in chunks) == "um dois três quatro cinco seis sete oito nove dez"
    assert all(c.pause_after_s == 0 for c in chunks)


def test_very_long_word_is_cut():
    chunks = texts("a" * 1000, 100)
    assert [len(c) for c in chunks] == [100] * 10


def test_url_is_never_split_even_when_longer_than_the_limit():
    url = "https://exemplo.com.br/um/caminho/muito/comprido.html?q=a,b;c:d&x=1.5"
    chunks = texts(f"Acesse {url} agora mesmo.", 30)
    assert url in chunks
    assert " ".join(chunks) == f"Acesse {url} agora mesmo."


@pytest.mark.parametrize(
    "fragment",
    [
        "Dr. Silva", "Dra. Ana", "Sr. João", "Sra. Maria", "Prof. Carlos", "Av. Paulista", "etc. Depois",
        "J. R. Souza", "p. ex. Este", "nº. 10", "Mr. Smith", "pág. 42",
    ],
)
def test_abbreviations_do_not_end_sentences(fragment):
    text = f"Falei com {fragment} ontem à tarde."
    for chunk in texts(text, 24):
        assert not chunk.endswith(fragment.split()[0]), chunk


def test_abbreviation_stays_with_the_following_word():
    chunks = texts("Bom dia para todos. O Dr. Silva chegou cedo hoje.", 28)
    assert any("Dr. Silva" in c for c in chunks)


@pytest.mark.parametrize("value", ["R$ 1.500,00", "US$ 3.14", "€ 20,5", "3.14159", "1.000.000"])
def test_numbers_and_money_are_atomic(value):
    for limit in range(len(value), len(value) + 25):
        chunks = texts(f"O valor total do pedido ficou em {value} na loja.", limit)
        assert any(value in c for c in chunks), (limit, chunks)


def test_paragraphs_are_never_merged_and_get_a_longer_pause():
    chunks = chunk_text("Primeiro.\n\nSegundo.")
    assert [c.text for c in chunks] == ["Primeiro.", "Segundo."]
    assert chunks[0].pause_after_s == PARAGRAPH_PAUSE_S > SENTENCE_PAUSE_S


def test_single_newline_after_punctuation_is_a_paragraph():
    assert texts("Primeiro.\nSegundo.") == ["Primeiro.", "Segundo."]


def test_hard_wrapped_lines_are_joined():
    assert texts("Esta frase foi\nquebrada no meio.") == ["Esta frase foi quebrada no meio."]


def test_cjk_punctuation_splits_without_spaces():
    chunks = chunk_text("今天天气很好。我们去公园散步吧！你觉得怎么样？", 20)
    assert [c.text for c in chunks] == ["今天天气很好。", "我们去公园散步吧！", "你觉得怎么样？"]
    assert chunks[0].pause_after_s == SENTENCE_PAUSE_S


def test_cjk_without_punctuation_is_cut_by_characters():
    text = "天" * 300
    chunks = texts(text, 100)
    assert "".join(chunks) == text
    assert all(len(c) <= 50 for c in chunks)  # a CJK character weighs double


def test_cjk_clauses():
    chunks = texts("今天天气很好，我们去公园散步，然后回家吃饭。", 20)
    assert chunks == ["今天天气很好，", "我们去公园散步，", "然后回家吃饭。"]


def test_closing_quotes_stay_with_the_sentence():
    assert texts('Ele disse: "Vamos embora." Depois saiu correndo.', 28) == [
        'Ele disse: "Vamos embora."',
        "Depois saiu correndo.",
    ]


def test_punctuation_only_pieces_are_dropped():
    assert texts("...\n\nOlá.\n\n---") == ["Olá."]
    assert chunk_text("... !!! —") == []


def test_dropped_paragraph_keeps_the_longer_pause():
    chunks = chunk_text("Olá.\n\n***\n\nTchau.")
    assert chunks[0].pause_after_s == PARAGRAPH_PAUSE_S
    assert chunks[-1].pause_after_s == 0


def test_nothing_is_lost_in_a_long_mixed_text():
    paragraph = (
        "O Dr. Silva pagou R$ 1.500,00 pelo equipamento, conforme combinado; a Sra. Souza conferiu. "
        "Visite www.exemplo.com.br para saber mais... Será que funciona? Sim! "
    )
    text = (paragraph * 8 + "\n\n") * 3
    chunks = texts(text)
    assert squash("".join(chunks)) == squash(text)
    assert all(0 < len(c) <= MAX_CHUNK_CHARS for c in chunks)
    assert len(chunks) < len(text) / 100


def test_endless_chain_of_abbreviations_is_still_cut_between_words():
    chunks = texts("etc. " * 200, 100)
    assert all(len(c) <= 100 for c in chunks)
    assert all(c.startswith("etc.") and c.endswith("etc.") for c in chunks)

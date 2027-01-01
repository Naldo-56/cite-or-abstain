from pipeline.chunk import split_line, split_sentences


def test_sentences_add_up_to_the_line():
    line = "Premier point. Deuxième point ? « Oui. » Fin."

    assert split_sentences(line) == ["Premier point. ", "Deuxième point ? ", "« Oui. » ", "Fin."]


def test_abbreviations_numbers_and_brackets_do_not_end_a_sentence():
    line = "Voir M. Martin, art. L. 1221-1 (ex : un CDI. Ou un CDD) pour 1 000. 5 € de plus."

    assert split_sentences(line) == [line]


def test_a_long_line_is_cut_between_sentences():
    line = "Un deux trois. Quatre cinq six. Sept huit neuf."

    assert split_line(line, 32) == ["Un deux trois. Quatre cinq six.", "Sept huit neuf."]


def test_a_sentence_longer_than_the_limit_stays_whole():
    long = "Le montant est de 1 000 000 euros au total."
    line = f"Court. {long} Fin."

    assert split_line(line, 12) == ["Court.", long, "Fin."]


def test_a_table_row_is_never_cut():
    row = "Cas: Le salarié est cadre. Il est payé. | Durée: 4 mois"

    assert split_line(row, 10) == [row]

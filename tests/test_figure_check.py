import pytest

from assistant.figure_check import check_figures

EQUAL = [
    ("1 500 €", "1500 euros"),
    ("1.500 €", "1\u202f500 €"),
    ("1 500,00 €", "1500 EUR"),
    ("€ 1500", "1 500 euros"),
    ("83 600 €", "83,6 k€"),
    ("83 600 €", "83,6 K €"),
    ("2 millions d'euros", "2 000 000 €"),
    ("1,5 M€", "1 500 000 euros"),
    ("3 milliards d'euros", "3 Md€"),
    ("50 centimes", "0,50 €"),
    ("5 %", "5%"),
    ("5 %", "5 pour cent"),
    ("5,50 %", "5,5 %"),
    ("3 salariés", "jusqu'à 3 personnes"),
    ("1er janvier 2027", "01/01/2027"),
    ("1er janvier 2027", "2027-01-01"),
    ("31 décembre 2027", "31.12.2027"),
    ("premier mars", "1er mars"),
    ("1er janvier", "1er janvier 2027"),
    ("janvier 2027", "le 15 janvier 2027"),
    ("en 2027", "à compter du 1er janvier 2027"),
    ("en 2027", "le barème 2027 est publié"),
    ("le barème 2027 est publié", "en 2027"),
    ("en janvier", "avant le 31 janvier"),
    ("le 31 janvier 2027", "du 1er au 31 janvier 2027"),
    ("le 1er janvier 2027", "du 1er au 31 janvier 2027"),
    ("à 14h30", "à 14 h 30"),
    ("à 14:30", "à 14 heures 30"),
]

DIFFERENT = [
    ("5 %", "5 €"),
    ("5 €", "5 %"),
    ("5 %", "5"),
    ("50 €", "50"),
    ("50", "50 €"),
    ("5 %", "50 %"),
    ("5 %", "5,5 %"),
    ("100 €", "2 100 €"),
    ("1 500 €", "1 500 $"),
    ("83 600 €", "83,6 €"),
    ("2 millions d'euros", "2 milliards d'euros"),
    ("20 €", "-20 €"),
    ("1,500 €", "1 500 €"),
    ("1,500 €", "1,5 €"),
    ("5 M€", "5 m€"),
    ("10 %", "10 ‰"),
    ("½", "0,5"),
    ("1er janvier 2027", "1er janvier"),
    ("1er janvier 2027", "1er janvier 2026"),
    ("1er janvier 2027", "janvier 2027"),
    ("2 janvier 2027", "01/02/2027"),
    ("janvier 2027", "février 2027"),
    ("15 mai", "le 15 du mois, en mai"),
    ("en 2027", "2027 €"),
    ("en 2027", "2\u202f027 salariés"),
    ("2027 salariés sont concernés", "depuis le 1er janvier 2027"),
    ("01/01/27", "01/01/2027"),
    ("31 avril 2027", "30 avril 2027"),
    ("à 14h30", "à 14h15"),
    ("à 14h30", "14 salariés et 30 associés"),
    ("1/3", "3/1"),
]


@pytest.mark.parametrize(("statement", "quote"), EQUAL)
def test_accepts_the_same_figure_written_differently(statement, quote):
    result = check_figures(statement, quote)

    assert result.ok
    assert result.missing == []


@pytest.mark.parametrize(("statement", "quote"), DIFFERENT)
def test_rejects_another_value_or_unit(statement, quote):
    result = check_figures(statement, quote)

    assert not result.ok
    assert result.missing


@pytest.mark.parametrize(
    "text",
    [
        "Le taux est de 1,500 % sur 2.1.3",
        "Une pièce P0 de 20 m² à 10k",
        "Aucun chiffre ici.",
        "Le 31 avril 2027, le 12/13 ou le 01/01/27 à 25h99",
    ],
)
def test_a_text_proves_itself(text):
    assert check_figures(text, text).ok


def test_lists_each_unproved_figure_once_as_written():
    statement = "La prime est de 1\u202f500 €, soit 1500 euros, avec 7 % et 3 parts."

    result = check_figures(statement, "La prime couvre 3 parts.")

    assert result.missing == ["1\u202f500 €", "7 %"]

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
    ("à 14h00", "à 14 heures"),
    ("2 mois", "deux mois"),
    ("un an", "1 année"),
    ("35 heures", "35h"),
    ("1,5 an", "un an et demi"),
    ("21 jours", "vingt et un jours"),
    ("71 salariés", "soixante et onze salariés"),
    ("75 salariés", "soixante-quinze salariés"),
    ("97 salariés", "quatre-vingt-dix-sept salariés"),
    ("80 salariés", "quatre-vingts salariés"),
    ("99 salariés", "nonante-neuf salariés"),
    ("100 %", "cent pour cent"),
    ("250 personnes", "deux cent cinquante personnes"),
    ("1 000 €", "mille euros"),
    ("3 200 €", "trois mille deux cents euros"),
    ("2 000 €", "2 mille euros"),
    ("1 000 000 €", "un million d'euros"),
    ("2 500 000 €", "2 millions 500 000 euros"),
    ("1 500 000 €", "un million et demi d'euros"),
    ("9 salariés", "neuf salariés"),
    ("un local neuf ou ancien", "un local"),
    ("une aide pour un salarié", "une aide"),
    ("2 mois", "de 2 à 3 mois"),
    ("un mois", "une à 3 semaines, soit un mois"),
    ("2 ans", "2, 3 ou 5 ans"),
    ("10 %", "entre 10 et 20 %"),
    ("5 000 €", "de 5 à 10 k€"),
    ("800 000 €", "de 800 000 à 1 million d'euros"),
    ("5 000 000 d'habitants", "entre 5 millions et 10 millions d'habitants"),
    ("10 jours ouvrés", "10 jours ouvrés"),
    ("20 m²", "20 mètres carrés"),
    ("5 km", "5 kilomètres"),
    ("6 mois", "les six derniers mois"),
    ("la 2e année", "la 2ème année"),
    ("le 1er salarié", "la 1re embauche"),
    ("le formulaire n° 2031", "formulaire 2031"),
    ("le formulaire 2042-C-PRO", "la déclaration 2042-C-PRO"),
    ("le cerfa n°11580*05", "cerfa 11580*05"),
    ("l'article L123-4", "à l'article L. 123-4"),
    ("l'article 51", "aux articles 50 et 51"),
    ("l'article 1", "à l'article 1er"),
    ("au 01 40 20 30 40", "appeler le 01 40 20 30 40"),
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
    ("2 mois", "2 ans"),
    ("2 mois", "60 jours"),
    ("3 mois", "1 trimestre"),
    ("10 jours", "10 jours ouvrés"),
    ("10 jours ouvrés", "10 jours calendaires"),
    ("deux mois", "trois mois"),
    ("un mois", "un délai"),
    ("un seul mois", "2 mois"),
    ("3 ans", "3 salariés"),
    ("3 salariés", "3 ans"),
    ("2 ans et demi", "2 ans"),
    ("soixante-dix salariés", "soixante salariés"),
    ("neuf salariés", "un salarié"),
    ("2 km", "2 kg"),
    ("20 m²", "20 m"),
    ("2 ans", "en 2 étapes puis 3 ans"),
    ("500 000 000 €", "de 500 à 1 million d'euros"),
    ("500 000 €", "2 millions 500 000 euros"),
    ("2 %", "2 établissements et 5 %"),
    ("la 2e année", "2 années"),
    ("la 2e année", "la 3e année"),
    ("le formulaire n° 2031", "le formulaire n° 2035"),
    ("le formulaire n° 2031", "en 2031"),
    ("en 2031", "le formulaire n° 2031"),
    ("50 salariés", "à l'article 50"),
    ("l'article 50", "50 salariés"),
    ("l'article 50", "le formulaire n° 50"),
    ("l'article L123-4", "l'article L123-5"),
    ("l'article L123-4", "l'article R123-4"),
    ("l'article 1.2", "l'article 12"),
    ("au 01 40 20 30 40", "au 01 40 20 30 41"),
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


_BELOW_TWENTY = [
    "zéro",
    "un",
    "deux",
    "trois",
    "quatre",
    "cinq",
    "six",
    "sept",
    "huit",
    "neuf",
    "dix",
    "onze",
    "douze",
    "treize",
    "quatorze",
    "quinze",
    "seize",
    "dix-sept",
    "dix-huit",
    "dix-neuf",
]


def _in_words(number):
    if number < 20:
        return _BELOW_TWENTY[number]
    if number == 100:
        return "cent"
    if number >= 80:
        return "quatre-vingts" if number == 80 else f"quatre-vingt-{_BELOW_TWENTY[number - 80]}"
    tens = {2: "vingt", 3: "trente", 4: "quarante", 5: "cinquante"}.get(number // 10, "soixante")
    rest = number - (60 if number >= 60 else number // 10 * 10)
    if not rest:
        return tens
    return (
        f"{tens} et {_BELOW_TWENTY[rest]}" if rest in (1, 11) else f"{tens}-{_BELOW_TWENTY[rest]}"
    )


def test_reads_every_number_word_from_zero_to_a_hundred():
    for number in range(101):
        words = f"{_in_words(number)} jours"

        assert check_figures(f"{number} jours", words).ok, words
        assert not check_figures(f"{number + 1} jours", words).ok, words

import pytest

from audiocurs.extract import Table
from audiocurs.normalize import describe, detect_language, speakable


@pytest.mark.parametrize("written, spoken", [
    ("• Potrivit art. 288 TFUE:", "Potrivit articolului două sute optzeci și opt te-fe-u-e:"),
    ("Art. 5 alin. (1) și (2) TUE.", "Articolul cinci alineatul unu și doi te-u-e."),
    ("Conform art. 258–260 TFUE.", "Conform articolelor două sute cincizeci și opt până la două sute șaizeci te-fe-u-e."),
    ("Repere: Ratti, 148/78; Dori, C-91/92.", "Repere: Ratti, o sută patruzeci și opt pe șaptezeci și opt; Dori, ce nouăzeci și unu pe nouăzeci și doi."),
    ("Aproximativ 37,5% dintre ei.", "Aproximativ treizeci și șapte virgulă cinci la sută dintre ei."),
    ("În vigoare la 1 ianuarie 1958.", "În vigoare la întâi ianuarie o mie nouă sute cincizeci și opt."),
    ("Sunt 2 state și 2 ani.", "Sunt două state și doi ani."),
    ("Populația: 19.053.815 locuitori", "Populația: nouăsprezece milioane cincizeci și trei de mii opt sute cincisprezece locuitori."),
    ("Nu este același lucru. [3, 4]", "Nu este același lucru."),
    ("Vezi https://eur-lex.europa.eu/a/b?c=1.", "Vezi link în document."),
    ("„Învăţarea” şi ştiinţa", '"Învățarea" și știința.'),
    ("Secolul XIX", "Secolul nouăsprezece."),
    ("ONU și NATO", "Onu și Nato."),
    ("Popławski II, C-573/17", "Popławski doi, ce cinci sute șaptezeci și trei pe șaptesprezece."),
    ("INTRODUCERE ÎN DREPT", "Introducere în drept."),
    ("• ---", ""),
])
def test_romanian_with_numbers_as_words(written, spoken):
    assert speakable(written, "ro", True) == spoken


def test_online_voices_keep_digits():
    assert speakable("Potrivit art. 288 TFUE, 37,5%", "ro", False) == "Potrivit articolului 288 te-fe-u-e, 37,5 la sută."


def test_other_languages():
    assert speakable("In 1998, 37.5% of 1,200 people, e.g. students [2].", "en", True) == (
        "In nineteen ninety-eight, thirty-seven point five percent of one thousand, two hundred people, for example students.")
    assert speakable("Глава 3", "ru", True) == "Глава три."


def test_language_detection():
    assert detect_language("Dreptul Uniunii Europene este o ordine juridică și se aplică în state.") == "ro"
    assert detect_language("The law of the European Union is a legal order and it applies to the states.") == "en"
    assert detect_language("Право Европейского союза") == "ru"
    assert detect_language("12345") == "ro"


def test_tables_are_read_row_by_row():
    table = Table([["Act", "Efect", "Vot?"], ["Directivă", "Indirect", "Da?"]])
    assert describe(table, "ro") == ["Urmează un tabel.", "Directivă. Efect: Indirect. Vot?: Da?", "Sfârșitul tabelului."]

"""Turn written text into text that sounds right when read aloud (Romanian, English, Russian)."""

import re

from num2words import num2words

from .extract import BULLET, Note, Table, fix_characters

LANGUAGES = ("ro", "en", "ru")
PHRASES = {
    "ro": dict(link="link în document", email="adresă de email", table="Urmează un tabel.", end="Sfârșitul tabelului.",
               image_only="Acest slide conține doar o imagine.", chart="Aici este un grafic.",
               speaker_notes="Notele prezentatorului.", part="Partea {n} din {total}.", slide="Slide {n}.",
               scanned="Atenție: documentul este scanat. Textul a fost recunoscut automat și poate conține greșeli.",
               page_unreadable="Pagina {page} nu a putut fi citită.", table_ai="Tabelul următor a fost citit cu inteligență artificială.",
               part_unconfirmed="Un fragment de pe pagina {page} nu a putut fi verificat și a fost omis.",
               table_lost="Atenție: pe această pagină este un tabel scanat, care poate fi incomplet."),
    "en": dict(link="link in the document", email="email address", table="A table follows.", end="End of table.",
               image_only="This slide has only an image.", chart="There is a chart here.",
               speaker_notes="Speaker notes.", part="Part {n} of {total}.", slide="Slide {n}.",
               scanned="Please note: this document is a scan. The text was recognised automatically and may contain mistakes.",
               page_unreadable="Page {page} could not be read.", table_ai="The next table was read by artificial intelligence.",
               part_unconfirmed="A passage on page {page} could not be verified and was left out.",
               table_lost="Please note: this page has a scanned table, which may be incomplete."),
    "ru": dict(link="ссылка в документе", email="адрес электронной почты", table="Далее таблица.", end="Конец таблицы.",
               image_only="На этом слайде только изображение.", chart="Здесь находится график.",
               speaker_notes="Заметки докладчика.", part="Часть {n} из {total}.", slide="Слайд {n}.",
               scanned="Внимание: это скан. Текст распознан автоматически и может содержать ошибки.",
               page_unreadable="Страницу {page} не удалось прочитать.", table_ai="Следующая таблица прочитана искусственным интеллектом.",
               part_unconfirmed="Фрагмент на странице {page} не удалось проверить, он пропущен.",
               table_lost="Внимание: на этой странице отсканированная таблица, она может быть неполной."),
}

COMMON_WORDS = {
    "ro": set("și în la de cu nu este sunt care pe din sau prin pentru că să se al ale a o un unei unui dintre".split()),
    "en": set("the of and to in is that for it as with are by this from be or which an not".split()),
}


def detect_language(text: str, default: str = "ro") -> str:
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return default
    if sum("а" <= c.lower() <= "я" or c in "ёЁ" for c in letters) > 0.5 * len(letters):
        return "ru"
    words = re.findall(r"[^\W\d_]+", text.lower())
    score = {lang: sum(w in common for w in words) for lang, common in COMMON_WORDS.items()}
    score["ro"] += sum(c in "ăâîșțşţĂÂÎȘȚŞŢ" for c in text)
    if max(score.values()) < 2 or score["ro"] == score["en"]:
        return default
    return max(score, key=score.get)


# ---------------------------------------------------------------- Romanian

NUM = r"\d+(?:[.,]\d+)*"
RO_ABBREVIATIONS = [
    (r"art\.\s*(?=\d+\s*(?:[-–,]|și\s)\s*\d)", "articolele "),
    (r"art\.", "articolul"), (r"alin\.", "alineatul"), (r"pct\.", "punctul"), (r"nr\.", "numărul"),
    (r"lit\.\s*(?=[\"a-z])", "litera "), (r"pag\.|pp\.|p\.(?=\s*\d)", "pagina"), (r"cap\.(?=\s*[\dIVX])", "capitolul"),
    (r"fig\.", "figura"), (r"tab\.", "tabelul"), (r"vol\.", "volumul"), (r"ed\.", "ediția"),
    (r"ș\.\s?a\.\s?m\.\s?d\.", "și așa mai departe"), (r"ș\.\s?a\.", "și altele"),
    (r"d\.\s?ex\.|de ex\.|ex\.", "de exemplu"), (r"etc\.(?=\s*(?:$|[A-ZĂÂÎȘȚ]))", "etcetera."), (r"etc\.?", "etcetera"),
    (r"cf\.", "conform"), (r"vs\.?", "versus"), (r"op\.\s?cit\.", "opera citată"), (r"ibid(?:em)?\.?", "ibidem"),
    (r"dvs\.", "dumneavoastră"), (r"prof\.", "profesor"), (r"univ\.", "universitar"), (r"conf\.", "conferențiar"),
    (r"lect\.", "lector"), (r"dr\.", "doctor"), (r"sec\.(?=\s*(?:al\s|[IVX]))", "secolul"), (r"aprox\.|cca\.?", "aproximativ"),
    (r"î\.\s?Hr\.", "înainte de Hristos"), (r"d\.\s?Hr\.", "după Hristos"), (r"mld\.", "miliarde"), (r"mil\.", "milioane"),
    (r"resp\.", "respectiv"), (r"i\.\s?e\.", "adică"), (r"e\.\s?g\.", "de exemplu"),
]
RO_ABBREVIATIONS = [(re.compile(rf"(?<![\w.]){p}", re.I), r) for p, r in RO_ABBREVIATIONS]

# "potrivit art. 5" is read "potrivit articolului 5"
GENITIVE_ARTICLE = re.compile(
    r"\b((?:potrivit|conform|contrar|prevederile|prevederilor|dispozițiile|dispozițiilor|condițiile|temeiul|baza|sensul|aplicarea|încălcarea)\s+)"
    r"art\.\s*(?=\d+(\s*(?:[-–,]|și\s)\s*\d)?)", re.I)

RO_LETTERS = dict(zip(
    "AĂÂBCDEFGHIÎJKLMNOPQRSȘTȚUVWXYZ",
    "a ă â be ce de e fe ge haș i î je ca le me ne o pe chiu re se șe te țe u ve dublu-ve ics igrec ze".split(),
))
RO_SAID_AS_WORDS = {"ONU", "NATO", "UNESCO", "UNICEF", "PESC", "CEDO", "ENEL", "OPEC", "SIDA", "COVID", "ANAF", "BENELUX", "ERASMUS", "EURATOM"}
VOWELS = "AĂÂEIÎOU"
MONTHS_RO = "ianuarie februarie martie aprilie mai iunie iulie august septembrie octombrie noiembrie decembrie".split()
ROMAN = re.compile(
    r"\b((?:capitol|secol|titl|anex|part|volum|punct|tem|secțiun|protocol|război(?:ul)? mondial)\w*(?:\s+al)?)\s+([IVXLC]+)\b(-lea|-a)?",
    re.I,
)


def _roman(value: str) -> int:
    total, digits = 0, [dict(I=1, V=5, X=10, L=50, C=100)[c] for c in value]
    for a, b in zip(digits, digits[1:] + [0]):
        total += -a if a < b else a
    return total


def _ro_acronym(m) -> str:
    word = m[0]
    if re.fullmatch(r"X{0,2}(?:IX|IV|V?I{0,3})", word):  # Popławski II, articolul IV
        return str(_roman(word))
    if word in RO_SAID_AS_WORDS or len(word) > 6:
        return word.capitalize()
    pronounceable = (
        len(word) > 3
        and not re.search(rf"[{VOWELS}]{{2}}|[^{VOWELS}]{{3}}|^[^{VOWELS}]{{2}}", word)
        and re.search(rf"[{VOWELS}]", word)
    )
    return word.capitalize() if pronounceable else "-".join(RO_LETTERS[c] for c in word)


def _shouting(text: str) -> bool:
    """A heading in capitals, rather than a sentence with acronyms in it."""
    letters = [c for c in text if c.isalpha()]
    return bool(re.search(r"[A-ZĂÂÎȘȚ]{6,}", text)) and sum(c.isupper() for c in letters) > 0.7 * len(letters)


def _date_ro(m) -> str:
    day, month, year = int(m[1]), int(m[2]), m[3]
    return f"{day} {MONTHS_RO[month - 1]} {year}" if 1 <= day <= 31 and 1 <= month <= 12 else m[0]


def _romanian(text: str) -> str:
    text = GENITIVE_ARTICLE.sub(lambda m: m[1] + ("articolelor " if m[2] else "articolului "), text)
    text = re.sub(r"\bEUR-Lex\b", "Eurlex", text)
    for pattern, replacement in RO_ABBREVIATIONS:
        text = pattern.sub(lambda m: replacement.capitalize() if m[0][0].isupper() else replacement, text)
    text = re.sub(r"\b(litera|punctul|alineatul)\s*\(?(\w{1,3})\)", r"\1 \2", text)
    text = re.sub(r"\((\d{1,3})\)", r"\1", text)  # alin. (1) și (2)
    text = re.sub(r"\b(\d{1,2})[./](\d{1,2})[./](\d{4})\b", _date_ro, text)
    text = re.sub(r"\b(\d{4})-(\d{2})-(\d{2})\b", lambda m: _date_ro([None, m[3], m[2], m[1]]) if int(m[2]) <= 12 else m[0], text)
    text = re.sub(rf"(?<![\d.,])1 (?={'|'.join(MONTHS_RO)})", "întâi ", text)
    text = re.sub(r"\bC-(?=\d)", "ce ", text)  # Court of Justice case numbers such as C-91/92
    text = re.sub(r"(?<=\d)\s?/\s?(?=\d)", " pe ", text)
    text = re.sub(r"\bși/sau\b", "și sau", text)
    text = re.sub(r"(?<=\d)\s?[-–—]\s?(?=\d)", " până la ", text)
    text = ROMAN.sub(lambda m: f"{m[1]} {_roman(m[2].upper())}{m[3] or ''}" if m[2].isupper() else m[0], text)
    for symbol, word in {"%": " la sută", "€": " euro", "$": " dolari", "£": " lire", "§": " paragraful ", "&": " și ",
                         "°C": " grade Celsius", "°": " grade", "≤": " mai mic sau egal cu ", "≥": " mai mare sau egal cu ",
                         "≠": " diferit de ", "≈": " aproximativ ", "×": " ori ", "±": " plus minus ",
                         " + ": " plus ", " = ": " egal ", " < ": " mai mic decât ", " > ": " mai mare decât "}.items():
        text = text.replace(symbol, word)
    if _shouting(text):
        return text.capitalize()
    return re.sub(r"(?<![\w])[A-ZĂÂÎȘȚ]{2,}(?![^\W\d_])", _ro_acronym, text)


FEMININE_II = re.compile(r"(?:ii|țări|părți|luni|săptămâni|dăți|cărți|vieți|nopți|sute|mii)$")


def _ro_number(value: int, following: str) -> str:
    """Romanian 1, 2 and 12 change with the noun: doi ani, două state, douăsprezece luni."""
    words = num2words(value, lang="ro")
    noun = following.lower()
    feminine = noun.endswith(("e", "uri")) or bool(FEMININE_II.search(noun)) and noun not in ("copii", "fii")
    if noun and feminine and noun not in ("de", "pe", "este", "ale", "care", "ce", "te", "se", "ne", "le", "martie", "aprilie", "iunie", "iulie",
                                          "septembrie", "octombrie", "noiembrie", "decembrie", "ianuarie", "februarie"):
        words = re.sub(r"doisprezece$", "douăsprezece", re.sub(r"\bdoi$", "două", words))
    return words


# ---------------------------------------------------------------- Numbers

def _say_numbers(text: str, lang: str) -> str:
    separator = {"ro": "punct", "en": "point", "ru": "точка"}[lang]

    def whole(digits: str, following: str = "", may_be_year: bool = True) -> str:
        if len(digits) > 12 or (len(digits) > 1 and digits[0] == "0"):
            return " ".join(num2words(int(d), lang=lang) for d in digits)
        value = int(digits)
        if lang == "ro":
            return _ro_number(value, following)
        if lang == "en" and may_be_year and len(digits) == 4 and 1100 <= value < 2100:
            return num2words(value, lang="en", to="year")
        return num2words(value, lang=lang)

    def say(m) -> str:
        raw, following = m[1], m[2] or ""
        thousands, decimal = (",", ".") if lang == "en" else (".", ",")
        if re.fullmatch(rf"\d{{1,3}}(?:[{thousands} ]\d{{3}})+(?:[{decimal}]\d+)?", raw):
            raw = raw.replace(thousands, "").replace(" ", "")
        if raw.isdigit():
            return whole(raw, following, may_be_year=raw == m[1])
        if re.fullmatch(rf"\d+[{decimal}]\d+", raw):
            a, b = re.split(r"[.,]", raw)
            joiner = {"ro": "virgulă", "en": "point", "ru": "запятая"}[lang]
            return f"{whole(a)} {joiner} {whole(b)}"
        return f" {separator} ".join(whole(d) for d in re.split(r"[.,]", raw))

    if lang == "ro":
        text = re.sub(r"\b(al|a)\s+(\d{1,3})-(lea|a)\b", lambda m: _ordinal_ro(m), text)
    text = re.sub(r"(?<=[^\W\d_])-?(?=\d)", " ", text)  # COVID-19, G7
    text = re.sub(r"(?<=\d)(?=[^\W\d_])", " ", text)
    return re.sub(rf"({NUM})(?=(?:\s+([^\W\d_]+))?)", say, text)


def _ordinal_ro(m) -> str:
    words = num2words(int(m[2]), lang="ro", to="ordinal")
    if m[1] == "al":
        return words
    words = re.sub(r"^al ", "a ", words)
    irregular = {"a doilea": "a doua", "a treilea": "a treia"}
    return irregular.get(words, re.sub(r"(?:u?lea)$", "a", words))


# ---------------------------------------------------------------- Everything together

URL = re.compile(r"(?:https?://|www\.)\S+?(?=[.,;:)\]\"]*(?:\s|$))")


def speakable(text: str, lang: str, spell_numbers: bool) -> str:
    """Clean one paragraph. spell_numbers writes digits out as words, which the offline voices need."""
    phrases = PHRASES[lang]
    text = fix_characters(text)
    text = re.sub(r"[•●○▪■□◦‣∙·➢➤✓❖*\uf000-\uf0ff]+", " ", BULLET.sub(lambda m: m[0] if re.search(r"[\w]", m[0]) else "", text))
    text = URL.sub(phrases["link"], text)
    text = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+\w", phrases["email"], text)
    text = re.sub(r"(?:,\s*)?\b(?:ECLI|LEGISSUM|CELEX|ISBN|ISSN|DOI)\s?:\s?[\w:./-]*\w|\b\d{5}[A-Z]{1,2}\d{4}\b|\b\d{5}[A-Z]/TXT\b", "", text)
    text = re.sub(r"\s?\[\d+(?:\s*[,;–-]\s*\d+)*\]", "", text)  # citation numbers like [3, 4]
    if lang == "ro":
        text = _romanian(text)
    else:
        between = {"en": " to ", "ru": " до "}[lang]
        text = re.sub(r"(?<=\d)\s?[–—]\s?(?=\d)", between, text)
        text = text.replace("%", {"en": " percent", "ru": " процентов"}[lang]).replace("&", {"en": " and ", "ru": " и "}[lang])
        if lang == "en":
            text = re.sub(r"\be\.\s?g\.,?", "for example", text)
            text = re.sub(r"\bi\.\s?e\.,?", "that is", text)
            text = re.sub(r"\betc\.", "et cetera", text)
    if spell_numbers:
        text = _say_numbers(text, lang)
    text = re.sub(r"(?<=\w)\s*/\s*(?=\w)", " ", text) if lang != "ro" else re.sub(r"(?<=\w)\s*/\s*(?=\w)", ", ", text)
    text = re.sub(r"\s[-–—]\s|\s?[–—]\s?|^[-–—]\s?", ", ", text)
    text = re.sub(r"[→⇒►=<>|_~^\\{}\[\]#]+", ", ", text)
    text = text.replace(" (", ", ").replace("(", " ").replace(")", ", ")
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)
    text = re.sub(r",(?:\s*,)+", ",", text)
    text = re.sub(r"([.:;!?])\s*,", r"\1", text)
    text = re.sub(r",\s*([.;:!?])", r"\1", text)
    text = re.sub(r"\.{2,}", ".", text).strip(" ,;")
    if not re.search(r"\w", text):
        return ""
    text = text[0].upper() + text[1:]
    if text.endswith(":"):
        return text
    return text if re.search(r"[.!?][\"']?$", text) else text + "."


def describe(item, lang: str) -> list[str]:
    """Plain sentences for one item of a section body."""
    if isinstance(item, Note):
        return [PHRASES[lang][item.kind].format(page=item.page)]
    if not isinstance(item, Table):
        return [item]
    header, *rows = item.rows
    spoken = [PHRASES[lang]["table"]]
    for row in rows:
        cells = [f"{h}: {c}" if h else c for h, c in zip(header[1:], row[1:]) if c]
        cells = [x.rstrip(" ;") for x in [row[0], *cells] if x]
        spoken.append(" ".join(x if x[-1] in ".!?" else f"{x}." for x in cells))
    return [*spoken, PHRASES[lang]["end"]]

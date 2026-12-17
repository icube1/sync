# coding=utf-8
"""Нормализация текста перед озвучкой: числа, даты, время, деньги, единицы.

Зачем: Qwen3-TTS на цифрах и датах «галлюцинирует» (пропускает, читает по одной
цифре, выдумывает слова). Поэтому весь текст переводится в слова ДО синтеза.

Порядок: спрятать ссылки/пути -> минус -> даты -> время -> деньги -> проценты ->
составные единицы -> диапазоны -> годы -> число+единица -> порядковые -> спрятать
идентификаторы (0.6B, М-5, версии) -> числа без единиц -> сокращения.
Спрятанное возвращается на место в конце.

Отключить: QWEN3_TTS_NORMALIZE=off.
"""

from __future__ import annotations

import os
import re

from num2words import num2words

MONTHS = (
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
)
MONTH_GEN = {m: i for i, m in enumerate(MONTHS, 1)}

DIGITS = ("ноль", "один", "два", "три", "четыре",
          "пять", "шесть", "семь", "восемь", "девять")

# единица -> (одна штука, 2-4, 5+, род, род.п. ед.ч. для дробей)
UNITS: dict[str, tuple] = {
    "км": ("километр", "километра", "километров", "m", "километра"),
    "м": ("метр", "метра", "метров", "m", "метра"),
    "см": ("сантиметр", "сантиметра", "сантиметров", "m", "сантиметра"),
    "мм": ("миллиметр", "миллиметра", "миллиметров", "m", "миллиметра"),
    "кг": ("килограмм", "килограмма", "килограммов", "m", "килограмма"),
    "г": ("грамм", "грамма", "граммов", "m", "грамма"),
    "т": ("тонна", "тонны", "тонн", "f", "тонны"),
    "л": ("литр", "литра", "литров", "m", "литра"),
    "мл": ("миллилитр", "миллилитра", "миллилитров", "m", "миллилитра"),
    "ч": ("час", "часа", "часов", "m", "часа"),
    "час": ("час", "часа", "часов", "m", "часа"),
    "часа": ("час", "часа", "часов", "m", "часа"),
    "часов": ("час", "часа", "часов", "m", "часа"),
    "мин": ("минута", "минуты", "минут", "f", "минуты"),
    "минут": ("минута", "минуты", "минут", "f", "минуты"),
    "с": ("секунда", "секунды", "секунд", "f", "секунды"),
    "сек": ("секунда", "секунды", "секунд", "f", "секунды"),
    "мс": ("миллисекунда", "миллисекунды", "миллисекунд", "f", "миллисекунды"),
    "дн": ("день", "дня", "дней", "m", "дня"),
    "день": ("день", "дня", "дней", "m", "дня"),
    "дня": ("день", "дня", "дней", "m", "дня"),
    "дней": ("день", "дня", "дней", "m", "дня"),
    "нед": ("неделя", "недели", "недель", "f", "недели"),
    "неделя": ("неделя", "недели", "недель", "f", "недели"),
    "недели": ("неделя", "недели", "недель", "f", "недели"),
    "недель": ("неделя", "недели", "недель", "f", "недели"),
    "мес": ("месяц", "месяца", "месяцев", "m", "месяца"),
    "месяц": ("месяц", "месяца", "месяцев", "m", "месяца"),
    "месяца": ("месяц", "месяца", "месяцев", "m", "месяца"),
    "месяцев": ("месяц", "месяца", "месяцев", "m", "месяца"),
    "год": ("год", "года", "лет", "m", "года"),
    "года": ("год", "года", "лет", "m", "года"),
    "году": ("год", "года", "лет", "m", "года"),
    "лет": ("год", "года", "лет", "m", "года"),
    "шт": ("штука", "штуки", "штук", "f", "штуки"),
    "штук": ("штука", "штуки", "штук", "f", "штуки"),
    "штуки": ("штука", "штуки", "штук", "f", "штуки"),
    "руб": ("рубль", "рубля", "рублей", "m", "рубля"),
    "рублей": ("рубль", "рубля", "рублей", "m", "рубля"),
    "рубля": ("рубль", "рубля", "рублей", "m", "рубля"),
    "рубль": ("рубль", "рубля", "рублей", "m", "рубля"),
    "процент": ("процент", "процента", "процентов", "m", "процента"),
    "процента": ("процент", "процента", "процентов", "m", "процента"),
    "процентов": ("процент", "процента", "процентов", "m", "процента"),
    "п": ("процент", "процента", "процентов", "m", "процента"),
    "гц": ("герц", "герца", "герц", "m", "герца"),
    "кгц": ("килогерц", "килогерца", "килогерц", "m", "килогерца"),
    "мгц": ("мегагерц", "мегагерца", "мегагерц", "m", "мегагерца"),
    "ггц": ("гигагерц", "гигагерца", "гигагерц", "m", "гигагерца"),
    "вт": ("ватт", "ватта", "ватт", "m", "ватта"),
    "квт": ("киловатт", "киловатта", "киловатт", "m", "киловатта"),
    "в": ("вольт", "вольта", "вольт", "m", "вольта"),
    "а": ("ампер", "ампера", "ампер", "m", "ампера"),
    "ма": ("миллиампер", "миллиампера", "миллиампер", "m", "миллиампера"),
    "байт": ("байт", "байта", "байт", "m", "байта"),
    "кб": ("килобайт", "килобайта", "килобайт", "m", "килобайта"),
    "мб": ("мегабайт", "мегабайта", "мегабайт", "m", "мегабайта"),
    "гб": ("гигабайт", "гигабайта", "гигабайт", "m", "гигабайта"),
    "тб": ("терабайт", "терабайта", "терабайт", "m", "терабайта"),
    "ккал": ("килокалория", "килокалории", "килокалорий", "f", "килокалории"),
    "млн": ("миллион", "миллиона", "миллионов", "m", "миллиона"),
    "млрд": ("миллиард", "миллиарда", "миллиардов", "m", "миллиарда"),
    "тыс": ("тысяча", "тысячи", "тысяч", "f", "тысячи"),
    "трлн": ("триллион", "триллиона", "триллионов", "m", "триллиона"),
    "градус": ("градус", "градуса", "градусов", "m", "градуса"),
    "градуса": ("градус", "градуса", "градусов", "m", "градуса"),
    "℃": ("градус", "градуса", "градусов", "m", "градуса"),
    "°c": ("градус", "градуса", "градусов", "m", "градуса"),
    "°": ("градус", "градуса", "градусов", "m", "градуса"),
    "fps": ("кадр", "кадра", "кадров", "m", "кадра"),
    "об": ("оборот", "оборота", "оборотов", "m", "оборота"),
}

CURRENCIES = {
    "₽": ("рубль", "рубля", "рублей", "m", "рубля"),
    "$": ("доллар", "доллара", "долларов", "m", "доллара"),
    "€": ("евро", "евро", "евро", "m", "евро"),
    "£": ("фунт", "фунта", "фунтов", "m", "фунта"),
    "¥": ("иена", "иены", "иен", "f", "иены"),
}

DENOMS = {1: ("десятая", "десятых"), 2: ("сотая", "сотых"),
          3: ("тысячная", "тысячных"), 4: ("десятитысячная", "десятитысячных")}

NUM = r"(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d+)(?:[.,]\d+)?"

_UNIT_ALT = "|".join(re.escape(u) for u in sorted(UNITS, key=len, reverse=True))
_MONTH_ALT = "|".join(MONTHS)
# денежные обозначения, часть из них — словами (нужна граница слова)
_CUR_ALT = r"₽|\$|€|£|¥|\bруб\b\.?|\bр\.|долл\b\.?|(?<![А-Яа-яЁё])евро"

_ORD_SUFFIX = r"ый|ий|ой|ая|я|ое|е|го|му|х|ю|й"

_PREP_CASES = {
    "genitive": {"с", "со", "из", "от", "до", "без", "для", "около", "более",
                 "менее", "после", "кроме", "у", "свыше", "вместо", "порядка"},
    "dative": {"к", "ко", "по"},
    "prepositional": {"о", "об", "обо", "при"},
}

_ABBREV = [
    (r"\bт\.\s*е\.", "то есть"),
    (r"\bт\.\s*д\.", "так далее"),
    (r"\bт\.\s*п\.", "тому подобное"),
    (r"\bт\.\s*к\.", "так как"),
    (r"\bдр\.", "другие"),
    (r"\bнапр\.", "например"),
    (r"\bмакс\.", "максимум"),
    (r"\bстр\.", "страница"),
    (r"\bрис\.", "рисунок"),
    (r"№\s*", "номер "),
]


def _is_off() -> bool:
    return str(os.environ.get("QWEN3_TTS_NORMALIZE", "on")).strip().lower() in (
        "off", "0", "no", "false", "нет",
    )


def _num2words(n: int, case: str = "nominative", gender: str = "m") -> str:
    try:
        return num2words(n, lang="ru", to="cardinal", case=case, gender=gender)
    except Exception:
        return str(n)


def _ordinal(n: int, case: str = "nominative", gender: str = "m") -> str:
    try:
        return num2words(n, lang="ru", to="ordinal", case=case, gender=gender)
    except Exception:
        return str(n)


def _plural_form(n: int, forms: tuple) -> str:
    one, few, many = forms
    if not few:
        return one
    n = abs(int(n))
    if n % 100 in (11, 12, 13, 14):
        return many
    last = n % 10
    if last == 1:
        return one
    if 2 <= last <= 4:
        return few
    return many


def _parse_num(s: str) -> tuple[int, str | None]:
    """'1 500' -> (1500, None); '2,5' -> (2, '5'); '0.75' -> (0, '75')."""
    s = s.replace("\u00a0", "").replace("\u202f", "").replace(" ", "").replace(",", ".")
    if "." in s:
        head, _, frac = s.partition(".")
        head = head.lstrip("+") or "0"
        frac = frac.rstrip("0") or "0"
        return int(head), frac
    return int(s.lstrip("+")), None


def _read_num(n: int, frac: str | None, case: str, gender: str) -> str:
    """Число словами. Дробь: 'два с половиной' / 'две целых пять десятых'."""
    if frac is not None:
        if frac == "5" and n >= 1 and case != "instrumental":
            return f"{_num2words(n, case, gender)} с половиной"
        denom = DENOMS.get(len(frac), ("десятая", "десятых"))
        frac_val = int(frac)
        whole = _num2words(n, case, "f") + " " + (
            "целая" if n % 10 == 1 and n % 100 != 11 else "целых")
        tail = _num2words(frac_val, case, "f") + " " + (
            denom[0] if frac_val == 1 else denom[1])
        return f"{whole} {tail}"
    return _num2words(n, case, gender)


def _unit_phrase(n: int, frac: str | None, unit: tuple, case: str = "nominative") -> str:
    if case == "genitive":
        # «около пяти километров», «около одного километра»
        form = unit[4] if (n % 10 == 1 and n % 100 != 11) else unit[2]
    elif frac is not None and unit[4]:
        form = unit[4]
    else:
        form = _plural_form(n, unit[:3])
    return f"{_read_num(n, frac, case, unit[3])} {form}"


def _read_digits(s: str) -> str:
    out = []
    for ch in s:
        if ch.isdigit():
            out.append(DIGITS[int(ch)])
        elif ch == ",":
            out.append("запятая")
        elif ch == ".":
            out.append("точка")
    return " ".join(out)


def _year_phrase(year: int, case: str = "nominative") -> str:
    return _ordinal(year, case, "m")


def _date_phrase(d: int, m: int, y: int | None = None, day_case: str = "nominative") -> str:
    day = _ordinal(max(1, min(31, d)), day_case, "n")
    if not (1 <= m <= 12):
        return day
    out = f"{day} {MONTHS[m - 1]}"
    if y:
        out += f" {_year_phrase(y, 'genitive')} года"
    return out


class _Stash:
    """«Не трогать»: подстановка без цифр, чтобы её не съели другие проходы."""

    def __init__(self) -> None:
        self.items: list[str] = []

    def put(self, s: str) -> str:
        self.items.append(s)
        return f"\ue000{chr(0xE100 + len(self.items) - 1)}\ue001"

    def restore(self, text: str) -> str:
        def back(m: re.Match) -> str:
            i = ord(m.group(1)) - 0xE100
            return self.items[i] if 0 <= i < len(self.items) else m.group(0)

        return re.sub("\ue000(.)\ue001", back, text)


def _protect_links(text: str, stash: _Stash) -> str:
    def keep(m: re.Match) -> str:
        return stash.put(m.group(0))

    for p in (r"https?://\S+", r"www\.\S+", r"\b[\w.+-]+@[\w-]+\.[\w.]+",
              r"[A-Za-z]:[\\/][^\s]+", r"(?:^|\s)/[\w./-]{4,}"):
        text = re.sub(p, keep, text)
    return text


def _protect_ids(text: str, stash: _Stash) -> str:
    """0.6B, М-5, 5G, версии 1.2.3, телефоны — не числа, их не переводим."""
    _DATE_LIKE = re.compile(r"^\d{1,2}[.]\d{1,2}[.]\d{2,4}$")
    _DATE_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
    _ORD_LIKE = re.compile(rf"^\d{{1,4}}[-‑]?(?:{_ORD_SUFFIX})$", re.IGNORECASE)

    def keep_phone(m: re.Match) -> str:
        s = m.group(0)
        if sum(ch.isdigit() for ch in s) < 10:
            return s
        return stash.put(s)

    def keep_version(m: re.Match) -> str:
        s = m.group(0)
        if _DATE_LIKE.match(s):
            return s                      # 09.11.2026 — дата, её обработает _dates
        return stash.put(s)

    text = re.sub(r"\d+(?:\.\d+){2,}", keep_version, text)
    text = re.sub(r"(?<!\w)\+?\d[\d\s()-]{8,}\d(?!\w)", keep_phone, text)

    def token(m: re.Match) -> str:
        """Токен со смесью букв и цифр: 0.6B, RTX4090, М-5, 4K. Это не число."""
        t = m.group(0)
        if not re.search(r"\d", t) or len(t) > 32:
            return t
        core = t.strip(".,;:!?()[]«»\"'…")
        if _ORD_LIKE.fullmatch(core):                       # 1-й, 2-я, 3-го
            return t
        if re.search(r"[A-Za-z]", t):                       # латиница + цифра
            return stash.put(t)
        if (re.search(r"[А-Яа-яЁё]", t) and len(core) <= 6
                and not re.search(r"[А-Яа-яЁё]{2}", t)):    # М-5, 5-я
            return stash.put(t)
        return t

    return re.sub(r"\S+", token, text)


def _strip_markdown(text: str) -> str:
    text = re.sub(r"```[\s\S]*?```", " ", text)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"(?<!\w)[*_#>]+|[*_]+(?!\w)", "", text)
    return text


def _minus(text: str) -> str:
    return re.sub(r"(^|[\s(–—-])[-−](?=\d)", r"\1минус ", text)


def _dates(text: str) -> str:
    """Даты в «человеческом» виде; годы — отдельным проходом после денег."""
    def dotted(m: re.Match) -> str:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if len(m.group(3)) == 2:
            y += 2000
        if not (1 <= mo <= 12 and 1 <= d <= 31):
            return m.group(0)
        return _date_phrase(d, mo, y)

    text = re.sub(
        r"(?<![\d.,])(\d{1,2})[./](\d{1,2})[./](\d{4}|\d{2})(?![\d.])", dotted, text)

    def iso(m: re.Match) -> str:
        return _date_phrase(int(m.group(3)), int(m.group(2)), int(m.group(1)))

    text = re.sub(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)", iso, text)

    def long_date(m: re.Match) -> str:
        d = int(m.group(1))
        mo = MONTH_GEN.get(m.group(2).lower())
        y = int(m.group(3)) if m.group(3) else None
        if y and len(str(y)) == 2:
            y += 2000
        if not mo or not (1 <= d <= 31):
            return m.group(0)
        # «с 1 января», «до 8 марта», «9 мая» — падеж по предлогу
        words = re.findall(r"[А-Яа-яЁё]+", m.string[: m.start()])
        day_case = "genitive" if words and words[-1].lower() in _PREP_CASES["genitive"] \
            else "nominative"
        return _date_phrase(d, mo, y, day_case)

    return re.sub(
        rf"\b(\d{{1,2}})\s+({_MONTH_ALT})(?:\s+(\d{{4}}))?(?:\s+(?:года|г\.))?",
        long_date, text, flags=re.IGNORECASE,
    )


def _years(text: str) -> str:
    """«2026 году», «2026 год», «2026 г.» — только с явным хвостом."""
    def repl(m: re.Match) -> str:
        y = int(m.group(1))
        if not (1500 <= y <= 2999):
            return m.group(0)
        tail = m.group(2).lower()
        case = "prepositional" if tail.startswith("году") else (
            "genitive" if tail.startswith("года") else "nominative")
        noun = "году" if case == "prepositional" else (
            "года" if case == "genitive" else "год")
        return f"{_year_phrase(y, case)} {noun}"

    return re.sub(r"(?<!\d)(\d{4})\s*(году|год|года|г\.)(?!\d)", repl, text,
                  flags=re.IGNORECASE)


def _times(text: str) -> str:
    def repl(m: re.Match) -> str:
        h, mi = int(m.group(1)), int(m.group(2))
        if h > 23 or mi > 59:
            return m.group(0)
        out = _unit_phrase(h, None, UNITS["ч"])
        if mi:
            out += " " + _unit_phrase(mi, None, UNITS["мин"])
        return out

    return re.sub(r"\b([01]?\d|2[0-3]):([0-5]\d)\b(?!:)", repl, text)


def _money(text: str) -> str:
    def repl(m: re.Match) -> str:
        n, frac = _parse_num(m.group(1))
        token = m.group(2).lower()
        if token.startswith(("руб", "р.")):
            symbol = "₽"
        elif token.startswith("долл"):
            symbol = "$"
        elif token.startswith("евро"):
            symbol = "€"
        else:
            symbol = m.group(2)
        words = re.findall(r"[А-Яа-яЁё]+", m.string[: m.start()])
        case = "genitive" if words and words[-1].lower() in _PREP_CASES["genitive"] \
            else "nominative"
        return _unit_phrase(n, frac, CURRENCIES[symbol], case)

    return re.sub(rf"({NUM})\s*({_CUR_ALT})", repl, text, flags=re.IGNORECASE)


def _percents(text: str) -> str:
    def repl(m: re.Match) -> str:
        n, frac = _parse_num(m.group(1))
        return _unit_phrase(n, frac, UNITS["процент"])

    return re.sub(rf"({NUM})\s*%", repl, text)


def _compound_units(text: str) -> str:
    """км/ч, м/с -> чтобы получить «шестьдесят километров в час»."""
    pairs = [
        (r"км\s*/\s*ч", "км в час"),
        (r"км\s*/\s*с", "км в секунду"),
        (r"м\s*/\s*с(?:²|2)?", "м в секунду"),
        (r"об\s*/\s*мин", "об в минуту"),
        (r"ГБ\s*/\s*с", "ГБ в секунду"),
        (r"Мбит\s*/\s*с", "Мбит в секунду"),
    ]
    for pat, rep in pairs:
        text = re.sub(pat, rep, text, flags=re.IGNORECASE)
    return text


def _ranges(text: str) -> str:
    def repl(m: re.Match) -> str:
        n1, f1 = _parse_num(m.group(1))
        n2, f2 = _parse_num(m.group(2))
        unit_key = (m.group(3) or "").strip().lower().rstrip(".")
        out = (f"от {_read_num(n1, f1, 'genitive', 'm')} "
               f"до {_read_num(n2, f2, 'genitive', 'm')}")
        if unit_key in UNITS:
            out += " " + UNITS[unit_key][2]
        return out

    return re.sub(
        rf"(?<![\w.,])({NUM})\s*[-–—]\s*({NUM})(?:\s*({_UNIT_ALT})\b\.?)?",
        repl, text, flags=re.IGNORECASE,
    )


def _unit_numbers(text: str) -> str:
    def repl(m: re.Match) -> str:
        n, frac = _parse_num(m.group(1))
        token = m.group(2).lower()
        unit = UNITS.get(token)
        if unit is None:
            return m.group(0)
        # «2 в 1», «3 в 2» — буква тут не единица измерения; «5 с половиной» — тоже
        rest = m.string[m.end():]
        if token in ("в", "а", "п", "о") and re.match(r"\s+\d", rest):
            return m.group(0)
        if token == "с" and re.match(r"\s+(?:половин|четверт|лишн)", rest):
            return m.group(0)
        tail = m.group(3) or ""
        if token == "fps":
            return f"{_read_num(n, frac, 'nominative', 'm')} кадров в секунду{'.' if '.' in tail else ''}"
        case = "nominative"
        words = re.findall(r"[А-Яа-яЁё]+", m.string[: m.start()])
        if words and words[-1].lower() in _PREP_CASES["genitive"]:
            case = "genitive"
        phrase = _unit_phrase(n, frac, unit, case)
        return phrase + ("." if "." in tail else "")

    return re.sub(rf"({NUM})\s*({_UNIT_ALT})(\b\.?|$)", repl, text, flags=re.IGNORECASE)


def _ordinals(text: str) -> str:
    suffix = {
        "й": ("nominative", "m"), "ый": ("nominative", "m"), "ой": ("nominative", "m"),
        "я": ("nominative", "f"), "ая": ("nominative", "f"),
        "е": ("nominative", "n"), "ое": ("nominative", "n"),
        "го": ("genitive", "m"), "му": ("dative", "m"),
        "ю": ("accusative", "f"), "х": ("genitive", "pl"),
    }

    def repl(m: re.Match) -> str:
        n = int(m.group(1))
        case, gender = suffix.get(m.group(2).lower(), ("nominative", "m"))
        if gender == "pl":
            return _num2words(n, "genitive", "m")      # «в трёх местах»
        return _ordinal(n, case, gender)

    return re.sub(
        rf"\b(\d{{1,4}})\s*[-‑]?({_ORD_SUFFIX})\b", repl, text, flags=re.IGNORECASE)


def _next_gender(text: str, end: int, n: int) -> str:
    """Род по следующему слову: «одна груша», «одно очко», «две груши», «два скрипта».

    Форма на «-и/-ы» однозначно женская; «-а/-я» бывает и у мужского род.п. ед.ч.
    («два скрипта»), поэтому её учитываем только при последней цифре 1.
    """
    m = re.match(r"\s+([А-Яа-яЁё-]+)", text[end:])
    if not m:
        return "m"
    w = m.group(1).lower()
    if w.endswith(("и", "ы")):
        return "f"
    if n % 10 == 1 and n % 100 != 11:
        if w.endswith(("а", "я")):
            return "f"
        if w.endswith(("о", "е")):
            return "n"
    return "m"


def _bare_numbers(text: str) -> str:
    def repl(m: re.Match) -> str:
        raw = m.group(1)
        n, frac = _parse_num(raw)
        digits = re.sub(r"\D", "", re.split(r"[.,]", raw)[0])
        if frac is None and len(digits) >= 7:
            return _read_digits(digits)
        case = "nominative"
        words = re.findall(r"[А-Яа-яЁё]+", text[: m.start()])
        if words:
            prev = words[-1].lower()
            for cname, preps in _PREP_CASES.items():
                if prev in preps:
                    case = cname
                    break
        gender = _next_gender(text, m.end(), n) if case == "nominative" else "m"
        return _read_num(n, frac, case, gender)

    return re.sub(rf"(?<![\w.,])({NUM})(?![\w])", repl, text)


def _abbrev(text: str) -> str:
    for pat, rep in _ABBREV:
        text = re.sub(pat, rep, text, flags=re.IGNORECASE)
    return text


def normalize(text: str) -> str:
    """Вернуть текст, пригодный для синтеза: без цифр, дат и сокращений."""
    if not text or _is_off():
        return text

    def step(fn, src: str) -> str:
        """Любой сбой одного прохода оставляет текст как есть — озвучка не ломается."""
        try:
            return fn(src)
        except Exception:
            return src

    stash = _Stash()
    out = step(_strip_markdown, text)
    out = step(lambda s: _protect_links(s, stash), out)
    out = step(lambda s: _protect_ids(s, stash), out)
    out = step(_minus, out)
    out = step(_dates, out)
    out = step(_times, out)
    out = step(_money, out)
    out = step(_percents, out)
    out = step(_compound_units, out)
    out = step(_ranges, out)
    out = step(_years, out)
    out = step(_unit_numbers, out)
    out = step(_ordinals, out)
    out = step(_bare_numbers, out)
    out = step(_abbrev, out)
    out = re.sub(r"[ \t]{2,}", " ", out)
    return stash.restore(out)


if __name__ == "__main__":
    import sys

    src = sys.argv[1] if len(sys.argv) > 1 else sys.stdin.read()
    print(normalize(src))

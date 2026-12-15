"""Choices and hints shared by the text dialogs."""

from core.text.capitalization import CAPITALIZE_LINES, CAPITALIZE_PARAGRAPHS, CAPITALIZE_SENTENCES
from core.text.title_case import SENTENCE, UPPER

TITLE_CASE_OPTIONS = ((UPPER, "ВСЕ ПРОПИСНЫЕ"), (SENTENCE, "Первая заглавная, остальные строчные"))

CAPITALIZATION_OPTIONS = (
    (CAPITALIZE_PARAGRAPHS, "после абзаца и конца предложения"),
    (CAPITALIZE_LINES, "Каждая строка с заглавной"),
    (CAPITALIZE_SENTENCES, "Только после конца предложения"),
)

CLEANUP_HINT = (
    "Двойные пробелы и пробелы в конце строки, внутри скобок и кавычек, перед , ; : ! ? и закрывающими скобками "
    "и кавычками (кроме кавычки, за которой сразу идёт слово: она открывающая); "
    "невидимые символы, неразрывные пробелы, ş ţ вместо ș ț, чужие апострофы, двойные запятые. "
    "Отступы в начале строк не меняются."
)
SPACE_AFTER_MARK_HINT = (
    "Пробел после , ; : ! ? … и после точки перед заглавной буквой, если дальше сразу идёт слово или открывающая "
    "кавычка: «слово,слово» → «слово, слово». Сокращения (т.е., А.С.), адреса (site.ro) и время (12:30) не меняются."
)
MIXED_LETTERS_HINT = "Одинаковые на вид буквы другого алфавита: например кириллическая «с» в латинском слове"

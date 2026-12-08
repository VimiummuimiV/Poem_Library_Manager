"""Shared choices for title and line capitalization in the text dialogs."""
from core.text.capitalization import CAPITALIZE_LINES, CAPITALIZE_PARAGRAPHS, CAPITALIZE_SENTENCES
from core.text.title_case import SENTENCE, UPPER

TITLE_CASE_OPTIONS = (
    (UPPER, "ВСЕ ПРОПИСНЫЕ"),
    (SENTENCE, "Первая заглавная, остальные строчные"),
)

CAPITALIZATION_OPTIONS = (
    (CAPITALIZE_PARAGRAPHS, "после абзаца и конца предложения"),
    (CAPITALIZE_LINES, "Каждая строка с заглавной"),
    (CAPITALIZE_SENTENCES, "Только после конца предложения"),
)

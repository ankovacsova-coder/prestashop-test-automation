"""Critical texts per locale; the typed record guarantees both locales define the same keys."""

from dataclasses import dataclass

from pages.locale import Locale


@dataclass(frozen=True, slots=True)
class LocaleTexts:
    html_lang: str
    search_placeholder: str
    add_to_cart_label: str


def get_texts(locale: Locale) -> LocaleTexts:
    from i18n.cs_cz import TEXTS as CS_TEXTS
    from i18n.en_us import TEXTS as EN_TEXTS

    return {"en": EN_TEXTS, "cs": CS_TEXTS}[locale]

"""Home page: opens a locale explicitly and exposes the header (4.2)."""

from playwright.sync_api import Page

from pages.components.header_component import HeaderComponent
from pages.locale import Locale
from pages.search_results_page import SearchResultsPage


class HomePage:
    def __init__(self, page: Page) -> None:
        self._page = page
        self.header = HeaderComponent(page)

    def open(self, locale: Locale) -> None:
        self._page.goto(f"/{locale}/")

    def search(self, term: str) -> SearchResultsPage:
        self.header.search(term)
        return SearchResultsPage(self._page)

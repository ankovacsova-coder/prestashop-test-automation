"""Guest checkout preparation (4.2): a guest cart and local guest inputs.

Creates neither an account nor an order. Submitting the guest form creates a guest customer
record that cannot sign in (accepted side effect, not an account under R-STATE-01); the cart
line added here is removed afterwards through `clean_cart`.
"""

from dataclasses import dataclass

import pytest
from playwright.sync_api import Page

from factories.address_factory import GuestCustomer, GuestFactory
from fixtures.app_fixtures import ProductInStock
from fixtures.cart_fixtures import CartTracker
from pages.checkout_page import CheckoutPage
from pages.home_page import HomePage
from pages.locale import Locale
from pages.product_detail_page import ProductDetailPage
from support.ids import new_run_id, utc_date


@dataclass(frozen=True, slots=True)
class GuestCheckout:
    checkout: CheckoutPage
    customer: GuestCustomer


class GuestCheckoutStarter:
    def __init__(
        self,
        page: Page,
        product: ProductInStock,
        cart: CartTracker,
        factory: GuestFactory,
    ) -> None:
        self._page = page
        self._product = product
        self._cart = cart
        self._factory = factory

    def start(self, locale: Locale, currency: str, country_iso: str = "CZ") -> GuestCheckout:
        """Explicit locale and currency, product in the cart, personal-information step open."""
        product = self._product
        self._cart.track(product.id_product, product.id_product_attribute)
        home = HomePage(self._page)
        home.open(locale)
        home.header.select_currency(currency)
        detail = ProductDetailPage(self._page)
        detail.open(locale, product.id_product, product.id_product_attribute)
        if product.attribute_value_id is not None:
            detail.select_variant(product.attribute_value_id)
        detail.add_to_cart()
        checkout = detail.proceed_to_cart().proceed_to_checkout()
        return GuestCheckout(checkout=checkout, customer=self._factory.create(country_iso))


@pytest.fixture(scope="session")
def guest_factory() -> GuestFactory:
    return GuestFactory(run_id=new_run_id(), utc_date=utc_date())


@pytest.fixture
def guest_checkout(
    page: Page,
    product_in_stock: ProductInStock,
    clean_cart: CartTracker,
    guest_factory: GuestFactory,
) -> GuestCheckoutStarter:
    return GuestCheckoutStarter(page, product_in_stock, clean_cart, guest_factory)

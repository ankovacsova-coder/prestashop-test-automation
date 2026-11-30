"""Validation of versioned data files against `data/schemas/` (4.2, 4.3)."""

import copy
import re
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from support.data_files import DATA_DIR, SCHEMA_DIR, load_data, load_json, load_schema

DATA_FILES = sorted(DATA_DIR.glob("*.json"))
SECRET_WORDS = re.compile(r"password|passwd|secret|token|api[_-]?key|authorization", re.IGNORECASE)
EMAIL = re.compile(r"[^\s\"']+@[^\s\"']+")


def _validator(name: str) -> Draft202012Validator:
    return Draft202012Validator(load_schema(name))


def test_data_files_exist() -> None:
    assert {path.stem for path in DATA_FILES} >= {"products", "catalog"}


@pytest.mark.parametrize("path", DATA_FILES, ids=lambda path: path.stem)
def test_every_data_file_has_a_valid_schema(path: Path) -> None:
    schema_path = SCHEMA_DIR / f"{path.stem}.schema.json"

    assert schema_path.is_file(), f"{path.name} has no schema in data/schemas/"
    Draft202012Validator.check_schema(load_json(schema_path))


@pytest.mark.parametrize("path", DATA_FILES, ids=lambda path: path.stem)
def test_data_file_conforms_to_its_schema(path: Path) -> None:
    errors = [error.message for error in _validator(path.stem).iter_errors(load_json(path))]

    assert not errors


@pytest.mark.parametrize("path", DATA_FILES, ids=lambda path: path.stem)
def test_data_file_contains_no_secret_or_personal_data(path: Path) -> None:
    text = path.read_text(encoding="utf-8")

    assert not SECRET_WORDS.search(text)
    assert not EMAIL.search(text)


def test_product_identifiers_are_unique() -> None:
    products = load_data("products")["products"]

    assert len({product["key"] for product in products}) == len(products)
    pairs = {(product["id_product"], product["id_product_attribute"]) for product in products}
    assert len(pairs) == len(products)


def test_attribute_value_id_is_present_exactly_for_products_with_combinations() -> None:
    for product in load_data("products")["products"]:
        has_combination = product["id_product_attribute"] != 0

        assert (product["attribute_value_id"] is not None) == has_combination


def test_search_term_is_part_of_the_api_name() -> None:
    for product in load_data("products")["products"]:
        assert product["search_term"].lower() in product["api_names"]["en"].lower()


def _break_missing_min_stock(data: dict[str, Any]) -> None:
    del data["products"][0]["min_stock"]


def _break_price_format(data: dict[str, Any]) -> None:
    data["products"][0]["ui_prices"]["CZK"]["regular"] = "34,75"


def _break_unknown_field(data: dict[str, Any]) -> None:
    data["products"][0]["status"] = "approved"


def _break_missing_language(data: dict[str, Any]) -> None:
    del data["products"][0]["api_names"]["cs"]


def _break_unknown_currency(data: dict[str, Any]) -> None:
    data["products"][0]["ui_prices"]["GBP"] = {"regular": "1.00", "discounted": None}


@pytest.mark.parametrize(
    "break_data",
    [
        _break_missing_min_stock,
        _break_price_format,
        _break_unknown_field,
        _break_missing_language,
        _break_unknown_currency,
    ],
)
def test_broken_products_data_is_rejected(break_data: Any) -> None:
    data = copy.deepcopy(load_data("products"))
    break_data(data)

    assert not _validator("products").is_valid(data)


def test_broken_catalog_data_is_rejected() -> None:
    data = copy.deepcopy(load_data("catalog"))
    data["currencies"] = ["CZK", "czk"]

    assert not _validator("catalog").is_valid(data)

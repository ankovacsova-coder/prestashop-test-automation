"""Prerequisite checks of an approved product shared by API tests and fixtures (R-PRE-02, 4.2).

Each function returns human-readable problems; an empty list means the prerequisite is met.
The row with `id_product_attribute = 0` is the product total and is used only for a product
without combinations.
"""

from collections.abc import Sequence
from typing import Any

from support.api_values import is_true


def stock_rows_for(
    rows: Sequence[dict[str, Any]], id_product_attribute: int
) -> list[dict[str, Any]]:
    return [row for row in rows if int(row["id_product_attribute"]) == id_product_attribute]


def stock_problems(expected: dict[str, Any], rows: Sequence[dict[str, Any]]) -> list[str]:
    key = expected["key"]
    matching = stock_rows_for(rows, expected["id_product_attribute"])
    if len(matching) != 1:
        return [f"Expected one stock row for {key}, found {len(matching)}"]
    row = matching[0]
    problems: list[str] = []
    if is_true(row["depends_on_stock"]):
        problems.append(
            f"Stock of {key} depends on advanced stock management; quantity is not authoritative"
        )
    if int(row["quantity"]) < expected["min_stock"]:
        problems.append(
            f"Stock of {key} is {int(row['quantity'])}, below min_stock {expected['min_stock']}"
        )
    return problems


def product_problems(
    expected: dict[str, Any],
    products: Sequence[dict[str, Any]],
    combinations: Sequence[dict[str, Any]],
) -> list[str]:
    key = expected["key"]
    if len(products) != 1:
        return [f"Approved product {key} was not found"]
    problems: list[str] = []
    if not is_true(products[0]["active"]):
        problems.append(f"Approved product {key} is not active")
    combination_ids = {int(combination["id"]) for combination in combinations}
    if expected["id_product_attribute"] == 0:
        if combination_ids:
            problems.append(f"Product {key} was approved without combinations")
    elif expected["id_product_attribute"] not in combination_ids:
        problems.append(f"Combination {expected['id_product_attribute']} of {key} was not found")
    return problems

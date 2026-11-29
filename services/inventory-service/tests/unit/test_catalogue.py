from decimal import Decimal

from app.main import DEV_PRODUCTS, _product_id


def test_catalogue_is_large_enough_to_look_like_a_store() -> None:
    assert len(DEV_PRODUCTS) >= 40


def test_skus_names_and_ids_are_unique() -> None:
    assert len({item["sku"] for item in DEV_PRODUCTS}) == len(DEV_PRODUCTS)
    assert len({item["name"] for item in DEV_PRODUCTS}) == len(DEV_PRODUCTS)
    assert len({item["id"] for item in DEV_PRODUCTS}) == len(DEV_PRODUCTS)


def test_prices_are_positive_and_stock_is_non_negative() -> None:
    for item in DEV_PRODUCTS:
        assert item["price"] > Decimal("0"), item["sku"]
        assert item["stock_qty"] >= 0, item["sku"]


def test_product_ids_are_stable_for_a_sku() -> None:
    assert _product_id("APP-TSH-CTN-025") == _product_id("APP-TSH-CTN-025")


def test_products_that_predate_sku_ids_keep_their_ids() -> None:
    by_sku = {item["sku"]: item for item in DEV_PRODUCTS}

    assert str(by_sku["ELC-HPH-NC-001"]["id"]) == "22222222-2222-2222-2222-222222222222"
    assert str(by_sku["HOM-BTL-STL-500"]["id"]) == "33333333-3333-3333-3333-333333333333"

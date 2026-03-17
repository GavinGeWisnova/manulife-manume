"""
Test script for Insurance MCP Server tools.
Tests each tool independently without running the full MCP server.
"""

import asyncio
import json
import sys
import os

# Add parent dir to path
sys.path.insert(0, os.path.dirname(__file__))

from server import (
    search_insurance_products,
    get_product_irr_data,
    calculate_premium_discount,
    compare_products,
    check_compliance,
    convert_currency,
    query_regulatory_info,
    calculate_irr,
    detect_misleading_rate,
    compare_promotions,
)


def test_tool(name, result_str):
    """Helper to print test results."""
    try:
        result = json.loads(result_str)
        status = result.get("status", "unknown")
        icon = "✅" if status == "success" else "❌"
        print(f"\n{icon} [{name}] Status: {status}")
        print(json.dumps(result, ensure_ascii=False, indent=2)[:500])
        if len(result_str) > 500:
            print(f"  ... (truncated, total {len(result_str)} chars)")
        return status == "success"
    except Exception as e:
        print(f"\n❌ [{name}] Error: {e}")
        return False


def main():
    print("=" * 60)
    print("Insurance MCP Server - Tool Tests")
    print("=" * 60)

    passed = 0
    total = 0

    # Test 1: Search products
    total += 1
    r = search_insurance_products(keyword="宏挚传承")
    if test_tool("search_insurance_products (keyword=宏挚传承)", r):
        passed += 1

    # Test 2: Search by company
    total += 1
    r = search_insurance_products(company="保诚")
    if test_tool("search_insurance_products (company=保诚)", r):
        passed += 1

    # Test 3: Get product IRR data
    total += 1
    r = get_product_irr_data(product_id="manulife_genesis", payment_term=5)
    if test_tool("get_product_irr_data (manulife_genesis, 5yr)", r):
        passed += 1

    # Test 4: Get specific year data
    total += 1
    r = get_product_irr_data(product_id="manulife_genesis", payment_term=5, year=20)
    if test_tool("get_product_irr_data (year=20)", r):
        passed += 1

    # Test 5: Calculate premium discount - Manulife 5yr
    total += 1
    r = calculate_premium_discount(
        product_id="manulife_genesis",
        total_premium_usd=250000,
        payment_term=5,
        advance_pay_all=True,
    )
    if test_tool("calculate_premium_discount (Manulife 5yr 250k)", r):
        passed += 1

    # Test 6: Calculate premium discount - Manulife 2yr
    total += 1
    r = calculate_premium_discount(
        product_id="manulife_genesis",
        total_premium_usd=250000,
        payment_term=2,
        advance_pay_all=True,
    )
    if test_tool("calculate_premium_discount (Manulife 2yr 250k)", r):
        passed += 1

    # Test 7: Compare products
    total += 1
    r = compare_products(
        product_ids=["manulife_genesis", "manulife_genesis_centurion", "prudential_egc"],
        total_premium_usd=250000,
        payment_term=5,
    )
    if test_tool("compare_products (3 products)", r):
        passed += 1

    # Test 8: Compliance check - clean text
    total += 1
    r = check_compliance(text="这款产品的预期IRR约为6%，但请注意这是非保证收益，实际回报可能高于或低于预期。")
    if test_tool("check_compliance (clean text)", r):
        passed += 1

    # Test 9: Compliance check - problematic text
    total += 1
    r = check_compliance(text="这款产品年化收益率高达117%，保证赚钱，稳赚不赔！")
    if test_tool("check_compliance (problematic text)", r):
        passed += 1

    # Test 10: Currency conversion (async)
    total += 1
    r = asyncio.run(convert_currency(amount=250000, from_currency="USD", to_currency="CNY"))
    if test_tool("convert_currency (250k USD -> CNY)", r):
        passed += 1

    # Test 11: Regulatory info
    total += 1
    r = query_regulatory_info(topic="冷静期", region="香港")
    if test_tool("query_regulatory_info (冷静期)", r):
        passed += 1

    # Test 12: IRR Calculator
    total += 1
    cash_flows = [-50000, -50000, -50000, -50000, -50000] + [0] * 14 + [716000]
    r = calculate_irr(cash_flows=cash_flows, description="宏挚传承 5年缴 第20年")
    if test_tool("calculate_irr (Genesis 20yr)", r):
        passed += 1

    # Test 13: Misleading rate detector
    total += 1
    r = detect_misleading_rate(
        total_premium=250000,
        cash_value=1250000,
        years=30,
        payment_term=5,
        claimed_rate=16.0,
    )
    if test_tool("detect_misleading_rate (16% claimed at 30yr)", r):
        passed += 1

    # Test 14: Compare promotions
    total += 1
    r = compare_promotions(
        product_ids=["manulife_genesis", "prudential_egc"],
        total_premium_usd=250000,
        payment_term=5,
    )
    if test_tool("compare_promotions (Manulife vs Prudential)", r):
        passed += 1

    # Test 15: Regulatory info - cross-border
    total += 1
    r = query_regulatory_info(topic="跨境投保")
    if test_tool("query_regulatory_info (跨境投保)", r):
        passed += 1

    print("\n" + "=" * 60)
    print(f"Results: {passed}/{total} tests passed")
    print("=" * 60)

    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())

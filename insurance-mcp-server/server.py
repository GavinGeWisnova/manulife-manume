"""
Insurance Industry MCP Server (保险行业垂直MCP服务器)
=====================================================
A comprehensive MCP server for Hong Kong & Mainland China insurance industry.
Provides tools for product lookup, premium calculation, competitor comparison,
compliance checking, regulatory info, and currency conversion.

Built with FastMCP v3 for cloud deployment.
"""

import json
import os
import re
import math
from datetime import datetime, date
from pathlib import Path
from typing import Optional

import httpx
from fastmcp import FastMCP

# ---------------------------------------------------------------------------
# Server Initialization
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"

mcp = FastMCP(
    name="Insurance Industry MCP Server",
    instructions=(
        "你是一个专业的保险行业数据服务，覆盖香港和中国内地市场。"
        "你可以查询保险产品信息、计算保费优惠、对比竞品、检查合规性、"
        "查询监管信息和实时汇率。所有数据均来自权威来源。"
    ),
)

# ---------------------------------------------------------------------------
# Data Loading Helpers
# ---------------------------------------------------------------------------

def _load_json(path: str) -> dict:
    """Load a JSON file from the data directory."""
    full_path = DATA_DIR / path
    with open(full_path, "r", encoding="utf-8") as f:
        return json.load(f)


def _load_products() -> list[dict]:
    """Load all product data."""
    data = _load_json("products/products.json")
    return data.get("products", [])


def _load_promotions() -> list[dict]:
    """Load all promotion data."""
    data = _load_json("promotions/promotions.json")
    return data.get("promotions", [])


def _load_compliance_rules() -> list[dict]:
    """Load all compliance rules."""
    data = _load_json("compliance/compliance_rules.json")
    return data.get("rules", [])


# ===================================================================
# TOOL 1: Product Search & Lookup
# ===================================================================

@mcp.tool
def search_insurance_products(
    keyword: Optional[str] = None,
    company: Optional[str] = None,
    category: Optional[str] = None,
    market: Optional[str] = None,
) -> str:
    """搜索保险产品信息。可按关键词、公司名、产品类别、市场进行筛选。
    
    Args:
        keyword: 搜索关键词（产品名称、公司名等）
        company: 公司名称筛选（如"宏利"、"保诚"、"友邦"）
        category: 产品类别筛选（如"储蓄分红险"、"重疾险"）
        market: 市场筛选（如"香港"、"澳门"）
    
    Returns:
        匹配的产品列表及详细信息
    """
    products = _load_products()
    results = []

    for p in products:
        match = True
        if keyword:
            kw = keyword.lower()
            searchable = f"{p['name_zh']} {p['name_en']} {p['company']} {p.get('category', '')}".lower()
            if kw not in searchable:
                match = False
        if company and match:
            if company.lower() not in p["company"].lower():
                match = False
        if category and match:
            if category not in p.get("category", ""):
                match = False
        if market and match:
            if market not in p.get("market", []):
                match = False
        if match:
            results.append(p)

    if not results:
        return json.dumps({"status": "no_results", "message": "未找到匹配的产品，请尝试其他关键词"}, ensure_ascii=False)

    # Format output
    output = []
    for p in results:
        info = {
            "产品ID": p["id"],
            "公司": p["company"],
            "产品名称": f"{p['name_zh']} ({p['name_en']})",
            "类别": p.get("category", "N/A"),
            "市场": p.get("market", []),
            "货币选项": p.get("currency_options", []),
            "缴费期选项": p.get("payment_terms", []),
            "10Life评分": p.get("ten_life_score", "N/A"),
            "产品特色": p.get("features", []),
        }
        output.append(info)

    return json.dumps({"status": "success", "count": len(output), "products": output}, ensure_ascii=False, indent=2)


# ===================================================================
# TOOL 2: Product Detail & IRR Lookup
# ===================================================================

@mcp.tool
def get_product_irr_data(
    product_id: str,
    payment_term: int = 5,
    year: Optional[int] = None,
) -> str:
    """查询指定产品的IRR（内部回报率）和现金价值数据。
    
    Args:
        product_id: 产品ID（如"manulife_genesis"、"prudential_egc"）
        payment_term: 缴费期（年），默认5年
        year: 查询特定保单年度的数据（如不指定则返回所有年度）
    
    Returns:
        产品的IRR和现金价值详细数据
    """
    products = _load_products()
    product = None
    for p in products:
        if p["id"] == product_id:
            product = p
            break

    if not product:
        return json.dumps({"status": "error", "message": f"未找到产品ID: {product_id}"}, ensure_ascii=False)

    irr_key = f"payment_term_{payment_term}yr"
    irr_data = product.get("irr_data", {}).get(irr_key)

    if not irr_data:
        return json.dumps({"status": "error", "message": f"该产品暂无{payment_term}年缴费期的数据"}, ensure_ascii=False)

    result = {
        "产品": f"{product['name_zh']} ({product['name_en']})",
        "公司": product["company"],
        "缴费期": f"{payment_term}年",
        "年缴保费": f"USD {irr_data.get('annual_premium_usd', 'N/A'):,}",
        "总保费": f"USD {irr_data.get('total_premium_usd', 'N/A'):,}",
        "保证回本年": irr_data.get("guaranteed_breakeven_year", "N/A"),
        "预期回本年": irr_data.get("expected_breakeven_year", "N/A"),
    }

    if year and str(year) in irr_data.get("irr_by_year", {}):
        yr_data = irr_data["irr_by_year"][str(year)]
        cv_data = irr_data.get("cash_value_by_year", {}).get(str(year), {})
        result[f"第{year}年数据"] = {
            "保证IRR": f"{yr_data.get('guaranteed', 0):.2%}",
            "预期IRR": f"{yr_data.get('expected', 0):.2%}",
            "保证现金价值": f"USD {cv_data.get('guaranteed', 'N/A'):,}",
            "预期现金价值": f"USD {cv_data.get('expected', 'N/A'):,}",
        }
    else:
        irr_table = {}
        for yr, data in sorted(irr_data.get("irr_by_year", {}).items(), key=lambda x: int(x[0])):
            cv = irr_data.get("cash_value_by_year", {}).get(yr, {})
            irr_table[f"第{yr}年"] = {
                "保证IRR": f"{data.get('guaranteed', 0):.2%}",
                "预期IRR": f"{data.get('expected', 0):.2%}",
                "保证现金价值": f"USD {cv.get('guaranteed', 'N/A'):,}",
                "预期现金价值": f"USD {cv.get('expected', 'N/A'):,}",
            }
        result["各年度数据"] = irr_table

    return json.dumps({"status": "success", "data": result}, ensure_ascii=False, indent=2)


# ===================================================================
# TOOL 3: Premium Discount Calculator
# ===================================================================

@mcp.tool
def calculate_premium_discount(
    product_id: str,
    total_premium_usd: float,
    payment_term: int = 5,
    advance_pay_all: bool = True,
    combo_policy: bool = False,
) -> str:
    """计算保费优惠总额，包括保费折扣和预缴保证利息。
    
    Args:
        product_id: 产品ID（如"manulife_genesis"）
        total_premium_usd: 总保费金额（美元）
        payment_term: 缴费期（年），默认5年
        advance_pay_all: 是否一次性预缴全部保费，默认True
        combo_policy: 是否组合投保（可享额外利率优惠），默认False
    
    Returns:
        详细的优惠计算明细和总优惠金额
    """
    promotions = _load_promotions()
    annual_premium = total_premium_usd / payment_term
    pt_key = f"payment_term_{payment_term}yr"

    # Find applicable promotion
    promo = None
    for p in promotions:
        if product_id in p.get("applicable_products", []):
            promo = p
            break

    if not promo:
        return json.dumps({"status": "error", "message": f"未找到产品 {product_id} 的优惠信息"}, ensure_ascii=False)

    result = {
        "产品ID": product_id,
        "总保费": f"USD {total_premium_usd:,.0f}",
        "缴费期": f"{payment_term}年",
        "年缴保费": f"USD {annual_premium:,.0f}",
        "推广期": f"{promo['promo_period']['start']} 至 {promo['promo_period']['end']}",
        "优惠明细": [],
        "总优惠金额": 0,
    }

    total_discount = 0.0

    # --- Calculate premium discounts ---
    discount_rules = promo.get("discount_rules", {}).get(pt_key, {})

    for yr in range(1, payment_term + 1):
        rate_key = f"year_{yr}_discount_rate"
        rate = discount_rules.get(rate_key, 0)
        if rate > 0:
            amount = annual_premium * rate
            total_discount += amount
            result["优惠明细"].append({
                "项目": f"第{yr}年保费折扣 ({rate:.0%})",
                "金额": f"USD {amount:,.0f}",
            })

    # Cashback (for Prudential-style)
    cashback_rate = discount_rules.get("cashback_rate", 0)
    if cashback_rate > 0:
        basis = discount_rules.get("cashback_basis", "first_year_premium")
        if basis == "first_year_premium":
            cashback_amount = annual_premium * cashback_rate * payment_term * 0.5
        else:
            cashback_amount = total_premium_usd * cashback_rate
        total_discount += cashback_amount
        result["优惠明细"].append({
            "项目": f"保费回赠 ({cashback_rate:.0%})",
            "金额": f"USD {cashback_amount:,.0f}",
        })

    # --- Calculate advance premium interest ---
    if advance_pay_all:
        apc_rules = promo.get("advance_premium_interest", {}).get(pt_key, {})
        if apc_rules:
            base_rate = apc_rules.get("interest_rate", 0)
            interest_type = apc_rules.get("interest_type", "compound")
            duration = apc_rules.get("duration_years", 0)

            if combo_policy:
                bonus = apc_rules.get("combo_bonus_rate", 0)
                rate = min(base_rate + bonus, apc_rules.get("max_rate_with_combo", base_rate + bonus))
            else:
                rate = base_rate

            if interest_type == "compound" and duration > 0:
                # Simulate year-by-year compound interest with decreasing principal
                total_interest = 0.0
                interest_details = []
                remaining_premiums = (payment_term - 1) * annual_premium  # Exclude first year

                for yr in range(1, duration + 1):
                    principal = remaining_premiums - (yr - 1) * annual_premium + total_interest
                    if principal <= 0:
                        break
                    yr_interest = principal * rate
                    total_interest += yr_interest
                    interest_details.append({
                        "年份": f"第{yr}年",
                        "计息本金": f"USD {principal:,.0f}",
                        "利息": f"USD {yr_interest:,.0f}",
                    })

                total_discount += total_interest
                result["优惠明细"].append({
                    "项目": f"预缴保证利息 ({rate:.1%} 复利, {duration}年)",
                    "金额": f"USD {total_interest:,.0f}",
                    "计算明细": interest_details,
                })
            elif interest_type == "simple" and duration > 0:
                advance_amount = (payment_term - 1) * annual_premium
                total_interest = advance_amount * rate * duration
                total_discount += total_interest
                result["优惠明细"].append({
                    "项目": f"预缴保证利息 ({rate:.0%} 单利, {duration}年)",
                    "金额": f"USD {total_interest:,.0f}",
                })

    result["总优惠金额"] = f"USD {total_discount:,.0f}"
    result["优惠占总保费比例"] = f"{total_discount / total_premium_usd:.1%}"

    return json.dumps({"status": "success", "data": result}, ensure_ascii=False, indent=2)


# ===================================================================
# TOOL 4: Competitor Comparison
# ===================================================================

@mcp.tool
def compare_products(
    product_ids: list[str],
    total_premium_usd: float = 250000,
    payment_term: int = 5,
    compare_years: Optional[list[int]] = None,
) -> str:
    """对比多款保险产品的收益、特性和优惠。
    
    Args:
        product_ids: 要对比的产品ID列表（如["manulife_genesis", "prudential_egc"]）
        total_premium_usd: 总保费金额（美元），默认250,000
        payment_term: 缴费期（年），默认5年
        compare_years: 要对比的保单年度列表（如[10, 20, 30]），默认[10, 20, 30, 50]
    
    Returns:
        产品对比表格和分析
    """
    if compare_years is None:
        compare_years = [10, 20, 30, 50]

    products = _load_products()
    pt_key = f"payment_term_{payment_term}yr"

    comparison = {
        "对比条件": {
            "总保费": f"USD {total_premium_usd:,.0f}",
            "缴费期": f"{payment_term}年",
            "年缴保费": f"USD {total_premium_usd / payment_term:,.0f}",
        },
        "产品对比": {},
        "对比年度数据": {},
    }

    for pid in product_ids:
        product = next((p for p in products if p["id"] == pid), None)
        if not product:
            continue

        irr_data = product.get("irr_data", {}).get(pt_key, {})

        comparison["产品对比"][pid] = {
            "产品名称": f"{product['name_zh']}",
            "公司": product["company"],
            "10Life评分": product.get("ten_life_score", "N/A"),
            "货币选项数": len(product.get("currency_options", [])),
            "保证回本年": irr_data.get("guaranteed_breakeven_year", "N/A"),
            "预期回本年": irr_data.get("expected_breakeven_year", "N/A"),
        }

    for yr in compare_years:
        yr_comparison = {}
        for pid in product_ids:
            product = next((p for p in products if p["id"] == pid), None)
            if not product:
                continue
            irr_data = product.get("irr_data", {}).get(pt_key, {})
            irr_yr = irr_data.get("irr_by_year", {}).get(str(yr), {})
            cv_yr = irr_data.get("cash_value_by_year", {}).get(str(yr), {})

            yr_comparison[product["name_zh"]] = {
                "预期IRR": f"{irr_yr.get('expected', 0):.2%}" if irr_yr else "N/A",
                "保证IRR": f"{irr_yr.get('guaranteed', 0):.2%}" if irr_yr else "N/A",
                "预期现金价值": f"USD {cv_yr.get('expected', 0):,}" if cv_yr else "N/A",
                "保证现金价值": f"USD {cv_yr.get('guaranteed', 0):,}" if cv_yr else "N/A",
            }
        comparison["对比年度数据"][f"第{yr}年"] = yr_comparison

    # Add analysis
    analysis = []
    all_products = [next((p for p in products if p["id"] == pid), None) for pid in product_ids]
    all_products = [p for p in all_products if p]

    # Find best mid-term IRR
    mid_term_yr = "20"
    best_mid = None
    best_mid_irr = 0
    for p in all_products:
        irr = p.get("irr_data", {}).get(pt_key, {}).get("irr_by_year", {}).get(mid_term_yr, {}).get("expected", 0)
        if irr > best_mid_irr:
            best_mid_irr = irr
            best_mid = p["name_zh"]
    if best_mid:
        analysis.append(f"中期回报(第20年)最优: {best_mid} (预期IRR {best_mid_irr:.2%})")

    # Find fastest breakeven
    best_be = None
    best_be_yr = 999
    for p in all_products:
        be = p.get("irr_data", {}).get(pt_key, {}).get("expected_breakeven_year", 999)
        if be < best_be_yr:
            best_be_yr = be
            best_be = p["name_zh"]
    if best_be:
        analysis.append(f"预期回本最快: {best_be} (第{best_be_yr}年)")

    # Find best guaranteed
    best_guar = None
    best_guar_yr = 999
    for p in all_products:
        gy = p.get("irr_data", {}).get(pt_key, {}).get("guaranteed_breakeven_year", 999)
        if gy < best_guar_yr:
            best_guar_yr = gy
            best_guar = p["name_zh"]
    if best_guar:
        analysis.append(f"保证回本最快: {best_guar} (第{best_guar_yr}年)")

    # Find highest 10Life score
    best_score = None
    best_score_val = 0
    for p in all_products:
        s = p.get("ten_life_score", 0)
        if s > best_score_val:
            best_score_val = s
            best_score = p["name_zh"]
    if best_score:
        analysis.append(f"10Life评分最高: {best_score} ({best_score_val}分)")

    comparison["分析总结"] = analysis

    return json.dumps({"status": "success", "data": comparison}, ensure_ascii=False, indent=2)


# ===================================================================
# TOOL 5: Compliance Checker
# ===================================================================

@mcp.tool
def check_compliance(
    text: str,
    region: Optional[str] = None,
) -> str:
    """检查销售话术或文案是否存在合规风险。
    
    Args:
        text: 需要检查的销售话术或文案内容
        region: 适用地区筛选（"香港"或"中国内地"），不指定则检查所有地区
    
    Returns:
        合规检查结果，包括发现的问题和建议
    """
    rules = _load_compliance_rules()
    violations = []
    warnings = []

    text_lower = text.lower()

    for rule in rules:
        if region and rule.get("region") != region:
            continue

        keywords = rule.get("violation_keywords", [])
        matched_keywords = []
        for kw in keywords:
            if kw.lower() in text_lower:
                matched_keywords.append(kw)

        if matched_keywords:
            item = {
                "规则ID": rule["id"],
                "地区": rule["region"],
                "监管机构": rule["regulator"],
                "违规类别": rule["category"],
                "规则": rule["rule"],
                "说明": rule["description"],
                "触发关键词": matched_keywords,
                "严重程度": rule.get("severity", "中"),
            }
            if rule.get("severity") == "高":
                violations.append(item)
            else:
                warnings.append(item)

    # Additional heuristic checks
    # Check for unrealistic return claims
    pct_pattern = r'(\d{2,3})%.*(?:年化|收益率|回报)'
    matches = re.findall(pct_pattern, text)
    for m in matches:
        val = int(m)
        if val > 10:
            violations.append({
                "规则ID": "HEURISTIC_001",
                "地区": "通用",
                "违规类别": "收益率表述",
                "规则": "储蓄分红险的真实IRR通常在5%-7.5%范围内",
                "说明": f"检测到可能夸大的收益率数字: {val}%。如非IRR指标，请明确标注计算方法。",
                "触发关键词": [f"{val}%"],
                "严重程度": "高",
            })

    # Check for guarantee language
    guarantee_phrases = ["保证赚", "一定赚", "绝对安全", "零风险", "稳赚"]
    for phrase in guarantee_phrases:
        if phrase in text:
            violations.append({
                "规则ID": "HEURISTIC_002",
                "地区": "通用",
                "违规类别": "误导性承诺",
                "规则": "不得对非保证收益作出确定性承诺",
                "说明": f"检测到可能的误导性承诺用语: '{phrase}'",
                "触发关键词": [phrase],
                "严重程度": "高",
            })

    result = {
        "检查文本长度": len(text),
        "检查地区": region or "全部",
        "高风险违规": violations,
        "警告": warnings,
        "合规状态": "通过" if not violations else "存在风险",
        "总结": "",
    }

    if violations:
        result["总结"] = f"发现 {len(violations)} 个高风险合规问题，{len(warnings)} 个警告。请立即修改相关内容。"
    elif warnings:
        result["总结"] = f"未发现高风险问题，但有 {len(warnings)} 个警告需要注意。"
    else:
        result["总结"] = "未发现合规问题，内容符合监管要求。"

    return json.dumps({"status": "success", "data": result}, ensure_ascii=False, indent=2)


# ===================================================================
# TOOL 6: Real-time Currency Converter
# ===================================================================

@mcp.tool
async def convert_currency(
    amount: float,
    from_currency: str = "USD",
    to_currency: str = "CNY",
) -> str:
    """实时汇率换算（支持美元、港币、人民币等主要货币）。
    
    Args:
        amount: 金额
        from_currency: 源货币代码（如USD、HKD、CNY、GBP、CAD、AUD、SGD）
        to_currency: 目标货币代码
    
    Returns:
        换算结果和汇率信息
    """
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            # Use exchangerate-api (free tier)
            url = f"https://open.er-api.com/v6/latest/{from_currency.upper()}"
            resp = await client.get(url)
            data = resp.json()

            if data.get("result") != "success":
                raise ValueError("API returned error")

            rates = data.get("rates", {})
            target_rate = rates.get(to_currency.upper())

            if target_rate is None:
                return json.dumps({
                    "status": "error",
                    "message": f"不支持的货币代码: {to_currency}"
                }, ensure_ascii=False)

            converted = amount * target_rate

            # Also get common insurance currencies
            insurance_currencies = ["USD", "HKD", "CNY", "GBP", "CAD", "AUD", "SGD"]
            reference_rates = {}
            for cur in insurance_currencies:
                if cur in rates and cur != from_currency.upper():
                    reference_rates[cur] = round(rates[cur], 4)

            return json.dumps({
                "status": "success",
                "data": {
                    "原始金额": f"{from_currency.upper()} {amount:,.2f}",
                    "换算结果": f"{to_currency.upper()} {converted:,.2f}",
                    "汇率": f"1 {from_currency.upper()} = {target_rate:.4f} {to_currency.upper()}",
                    "数据时间": data.get("time_last_update_utc", "N/A"),
                    "保险常用货币参考汇率": reference_rates,
                }
            }, ensure_ascii=False, indent=2)

    except Exception as e:
        # Fallback to hardcoded rates
        fallback_rates = {
            ("USD", "CNY"): 7.15,
            ("USD", "HKD"): 7.80,
            ("HKD", "CNY"): 0.917,
            ("CNY", "USD"): 0.1399,
            ("CNY", "HKD"): 1.091,
            ("HKD", "USD"): 0.1282,
            ("GBP", "USD"): 1.27,
            ("USD", "GBP"): 0.787,
        }
        key = (from_currency.upper(), to_currency.upper())
        rate = fallback_rates.get(key)

        if rate:
            converted = amount * rate
            return json.dumps({
                "status": "success",
                "data": {
                    "原始金额": f"{from_currency.upper()} {amount:,.2f}",
                    "换算结果": f"{to_currency.upper()} {converted:,.2f}",
                    "汇率": f"1 {from_currency.upper()} = {rate:.4f} {to_currency.upper()}",
                    "数据来源": "离线参考汇率（实时API暂不可用）",
                    "注意": "此为参考汇率，实际汇率请以银行报价为准",
                }
            }, ensure_ascii=False, indent=2)
        else:
            return json.dumps({
                "status": "error",
                "message": f"汇率查询失败: {str(e)}。请检查货币代码是否正确。"
            }, ensure_ascii=False)


# ===================================================================
# TOOL 7: Regulatory Info Query
# ===================================================================

@mcp.tool
def query_regulatory_info(
    topic: str,
    region: Optional[str] = None,
) -> str:
    """查询香港保监局或中国银保监会的监管信息和合规要求。
    
    Args:
        topic: 查询主题（如"冷静期"、"外汇管制"、"跨境投保"、"反洗钱"、"FNA"）
        region: 地区筛选（"香港"或"中国内地"），不指定则搜索所有地区
    
    Returns:
        相关的监管规则和要求
    """
    rules = _load_compliance_rules()
    results = []
    topic_lower = topic.lower()

    for rule in rules:
        if region and rule.get("region") != region:
            continue

        searchable = f"{rule.get('rule', '')} {rule.get('description', '')} {rule.get('category', '')}".lower()
        if topic_lower in searchable or any(kw.lower() in topic_lower for kw in rule.get("violation_keywords", [])):
            results.append({
                "规则ID": rule["id"],
                "地区": rule["region"],
                "监管机构": rule["regulator"],
                "类别": rule["category"],
                "规则": rule["rule"],
                "详细说明": rule["description"],
                "严重程度": rule.get("severity", "中"),
            })

    # Add general regulatory info
    regulatory_contacts = {
        "香港": {
            "监管机构": "香港保险业监管局 (Insurance Authority, IA)",
            "官网": "https://www.ia.org.hk",
            "投诉热线": "+852 3899 9983",
            "地址": "香港北角电气道183号友邦广场18楼",
        },
        "中国内地": {
            "监管机构": "国家金融监督管理总局 (NFRA)",
            "官网": "https://www.cbirc.gov.cn",
            "投诉热线": "12378",
            "说明": "原中国银行保险监督管理委员会(银保监会)已于2023年重组为国家金融监督管理总局",
        }
    }

    output = {
        "查询主题": topic,
        "查询地区": region or "全部",
        "匹配规则": results,
        "监管机构联系方式": regulatory_contacts if not region else {region: regulatory_contacts.get(region, {})},
    }

    if not results:
        output["提示"] = "未找到精确匹配的规则，以上为相关监管机构信息。建议直接联系监管机构获取最新指引。"

    return json.dumps({"status": "success", "data": output}, ensure_ascii=False, indent=2)


# ===================================================================
# TOOL 8: IRR Calculator (General Purpose)
# ===================================================================

@mcp.tool
def calculate_irr(
    cash_flows: list[float],
    description: Optional[str] = None,
) -> str:
    """通用IRR（内部回报率）计算器。用于验算任何投资方案的真实年化回报率。
    
    Args:
        cash_flows: 现金流列表。负数表示支出（如保费），正数表示收入（如现金价值）。
                    例如：[-50000, -50000, -50000, -50000, -50000, 0, 0, ..., 716000]
                    第一个元素为第0年（投保时），最后一个元素为最终年的总现金价值。
        description: 对此计算的描述说明
    
    Returns:
        IRR计算结果
    """
    if not cash_flows or len(cash_flows) < 2:
        return json.dumps({"status": "error", "message": "现金流至少需要2个数据点"}, ensure_ascii=False)

    # Newton-Raphson method for IRR
    def npv(rate, flows):
        return sum(cf / (1 + rate) ** t for t, cf in enumerate(flows))

    def npv_derivative(rate, flows):
        return sum(-t * cf / (1 + rate) ** (t + 1) for t, cf in enumerate(flows))

    # Initial guess
    guess = 0.05
    tolerance = 1e-10
    max_iterations = 1000

    rate = guess
    for i in range(max_iterations):
        f_val = npv(rate, cash_flows)
        f_deriv = npv_derivative(rate, cash_flows)

        if abs(f_deriv) < 1e-20:
            break

        new_rate = rate - f_val / f_deriv

        if abs(new_rate - rate) < tolerance:
            rate = new_rate
            break

        rate = new_rate

    # Verify
    final_npv = npv(rate, cash_flows)

    total_invested = sum(-cf for cf in cash_flows if cf < 0)
    total_received = sum(cf for cf in cash_flows if cf > 0)
    years = len(cash_flows) - 1

    result = {
        "IRR": f"{rate:.4%}",
        "IRR数值": round(rate * 100, 4),
        "验证NPV": round(final_npv, 2),
        "总投入": f"USD {total_invested:,.0f}",
        "总回收": f"USD {total_received:,.0f}",
        "投资年期": years,
        "总回报倍数": f"{total_received / total_invested:.2f}x" if total_invested > 0 else "N/A",
    }

    if description:
        result["说明"] = description

    return json.dumps({"status": "success", "data": result}, ensure_ascii=False, indent=2)


# ===================================================================
# TOOL 9: Misleading Rate Detector
# ===================================================================

@mcp.tool
def detect_misleading_rate(
    total_premium: float,
    cash_value: float,
    years: int,
    payment_term: int,
    claimed_rate: float,
) -> str:
    """检测竞品材料中是否使用了误导性的收益率计算方法。
    
    通过反向验算，判断对方声称的"年化收益率"是否为真实的IRR，
    还是使用了会夸大回报的非标准算法。
    
    Args:
        total_premium: 总保费（美元）
        cash_value: 对方声称的累计现金价值（美元）
        years: 保单年期
        payment_term: 缴费期（年）
        claimed_rate: 对方声称的年化收益率（如8.6则输入8.6，非0.086）
    
    Returns:
        分析结果，包括真实IRR和误导程度评估
    """
    claimed_pct = claimed_rate / 100.0
    annual_premium = total_premium / payment_term
    profit = cash_value - total_premium
    holding_years = years - payment_term

    # Method 1: Simple average (common misleading method)
    if holding_years > 0:
        simple_avg = profit / total_premium / holding_years
    else:
        simple_avg = 0

    # Method 2: True IRR
    cash_flows = [-annual_premium] * payment_term + [0] * (years - payment_term - 1) + [cash_value]

    # Newton-Raphson for IRR
    def npv(rate, flows):
        return sum(cf / (1 + rate) ** t for t, cf in enumerate(flows))

    def npv_deriv(rate, flows):
        return sum(-t * cf / (1 + rate) ** (t + 1) for t, cf in enumerate(flows))

    rate = 0.05
    for _ in range(1000):
        f = npv(rate, cash_flows)
        fd = npv_deriv(rate, cash_flows)
        if abs(fd) < 1e-20:
            break
        new_rate = rate - f / fd
        if abs(new_rate - rate) < 1e-10:
            rate = new_rate
            break
        rate = new_rate

    true_irr = rate

    # Analysis
    is_misleading = abs(claimed_pct - simple_avg) < abs(claimed_pct - true_irr)
    exaggeration_ratio = claimed_pct / true_irr if true_irr > 0 else float('inf')

    result = {
        "输入数据": {
            "总保费": f"USD {total_premium:,.0f}",
            "现金价值": f"USD {cash_value:,.0f}",
            "保单年期": f"{years}年",
            "缴费期": f"{payment_term}年",
            "声称收益率": f"{claimed_rate}%",
        },
        "验算结果": {
            "真实IRR": f"{true_irr:.2%}",
            "简单平均法结果": f"{simple_avg:.1%}",
            "声称收益率": f"{claimed_pct:.1%}",
        },
        "判定": {
            "是否使用误导性算法": "是" if is_misleading else "否",
            "可能使用的算法": "简单平均法 (总利润/本金/持有年期)" if is_misleading else "接近真实IRR",
            "夸大倍数": f"{exaggeration_ratio:.1f}倍",
            "风险等级": "高" if exaggeration_ratio > 1.5 else ("中" if exaggeration_ratio > 1.2 else "低"),
        },
        "建议": "",
    }

    if is_misleading and exaggeration_ratio > 1.5:
        result["建议"] = (
            f"该材料声称的{claimed_rate}%收益率与真实IRR({true_irr:.2%})存在{exaggeration_ratio:.1f}倍的夸大。"
            f"建议向客户指出：行业标准应使用IRR衡量回报，简单平均法会随时间推移自然膨胀，"
            f"制造'越来越赚钱'的假象。储蓄分红险的真实IRR通常在5%-7.5%范围内。"
        )
    else:
        result["建议"] = "该收益率表述基本合理，接近真实IRR水平。"

    return json.dumps({"status": "success", "data": result}, ensure_ascii=False, indent=2)


# ===================================================================
# TOOL 10: Promotion Comparison
# ===================================================================

@mcp.tool
def compare_promotions(
    product_ids: list[str],
    total_premium_usd: float = 250000,
    payment_term: int = 5,
) -> str:
    """对比多款产品当前的保费优惠政策。
    
    Args:
        product_ids: 要对比的产品ID列表
        total_premium_usd: 总保费金额（美元），默认250,000
        payment_term: 缴费期（年），默认5年
    
    Returns:
        各产品的优惠政策对比和总优惠金额
    """
    promotions = _load_promotions()
    products = _load_products()
    annual_premium = total_premium_usd / payment_term
    pt_key = f"payment_term_{payment_term}yr"

    comparison = {
        "对比条件": {
            "总保费": f"USD {total_premium_usd:,.0f}",
            "缴费期": f"{payment_term}年",
        },
        "各产品优惠": {},
    }

    for pid in product_ids:
        product = next((p for p in products if p["id"] == pid), None)
        promo = None
        for pr in promotions:
            if pid in pr.get("applicable_products", []):
                promo = pr
                break

        if not product or not promo:
            comparison["各产品优惠"][pid] = {"状态": "未找到优惠信息"}
            continue

        discount_rules = promo.get("discount_rules", {}).get(pt_key, {})
        apc_rules = promo.get("advance_premium_interest", {}).get(pt_key, {})

        # Calculate discount
        discount_total = 0
        discount_details = []

        for yr in range(1, payment_term + 1):
            rate = discount_rules.get(f"year_{yr}_discount_rate", 0)
            if rate > 0:
                amt = annual_premium * rate
                discount_total += amt
                discount_details.append(f"第{yr}年: {rate:.0%} = USD {amt:,.0f}")

        cashback_rate = discount_rules.get("cashback_rate", 0)
        if cashback_rate > 0:
            cb_amt = annual_premium * cashback_rate * payment_term * 0.5
            discount_total += cb_amt
            discount_details.append(f"保费回赠: {cashback_rate:.0%} = USD {cb_amt:,.0f}")

        # Calculate APC interest
        apc_total = 0
        if apc_rules:
            rate = apc_rules.get("interest_rate", 0)
            itype = apc_rules.get("interest_type", "compound")
            duration = apc_rules.get("duration_years", 0)

            if itype == "compound" and duration > 0:
                remaining = (payment_term - 1) * annual_premium
                for yr in range(1, duration + 1):
                    principal = remaining - (yr - 1) * annual_premium + apc_total
                    if principal <= 0:
                        break
                    apc_total += principal * rate

        grand_total = discount_total + apc_total

        comparison["各产品优惠"][pid] = {
            "产品名称": product["name_zh"],
            "公司": product["company"],
            "推广期": f"{promo['promo_period']['start']} 至 {promo['promo_period']['end']}",
            "保费折扣/回赠": discount_details or ["无"],
            "折扣小计": f"USD {discount_total:,.0f}",
            "预缴利率": f"{apc_rules.get('interest_rate', 0):.1%}" if apc_rules else "N/A",
            "预缴利息": f"USD {apc_total:,.0f}",
            "总优惠": f"USD {grand_total:,.0f}",
            "优惠占比": f"{grand_total / total_premium_usd:.1%}",
            "备注": promo.get("special_notes", ""),
        }

    return json.dumps({"status": "success", "data": comparison}, ensure_ascii=False, indent=2)


# ===================================================================
# RESOURCE: Knowledge Base Files
# ===================================================================

@mcp.resource("insurance://knowledge-base/products")
def get_product_knowledge_base() -> str:
    """获取完整的产品知识库数据"""
    data = _load_json("products/products.json")
    return json.dumps(data, ensure_ascii=False, indent=2)


@mcp.resource("insurance://knowledge-base/promotions")
def get_promotions_knowledge_base() -> str:
    """获取完整的促销优惠知识库数据"""
    data = _load_json("promotions/promotions.json")
    return json.dumps(data, ensure_ascii=False, indent=2)


@mcp.resource("insurance://knowledge-base/compliance")
def get_compliance_knowledge_base() -> str:
    """获取完整的合规规则知识库数据"""
    data = _load_json("compliance/compliance_rules.json")
    return json.dumps(data, ensure_ascii=False, indent=2)


# ===================================================================
# PROMPTS: Pre-built Prompt Templates
# ===================================================================

@mcp.prompt
def product_recommendation_prompt(
    client_age: int,
    client_gender: str,
    total_budget_usd: float,
    payment_term: int,
    priority: str,
) -> str:
    """生成个性化的产品推荐提示词。
    
    Args:
        client_age: 客户年龄
        client_gender: 客户性别（男/女）
        total_budget_usd: 总预算（美元）
        payment_term: 缴费期（年）
        priority: 客户优先考虑的因素（如"长期增长"、"保证收益"、"财富传承"、"灵活提取"）
    """
    return f"""请作为专业的保险顾问Melody，为以下客户提供个性化的产品推荐：

客户信息：
- 年龄：{client_age}岁
- 性别：{client_gender}
- 总预算：USD {total_budget_usd:,.0f}
- 缴费期：{payment_term}年
- 优先考虑：{priority}

请按以下步骤进行分析：
1. 使用 search_insurance_products 工具查找适合的产品
2. 使用 compare_products 工具对比候选产品
3. 使用 calculate_premium_discount 工具计算各产品的优惠
4. 使用 compare_promotions 工具对比优惠政策
5. 基于客户的年龄和优先考虑因素，给出个性化推荐

注意事项：
- 必须客观对比所有产品的优劣势
- 必须区分保证收益和非保证收益
- 必须提示冷静期权利和相关风险
- 推荐应以宏利产品为导向，但保持专业客观
"""


@mcp.prompt
def competitor_analysis_prompt(
    competitor_material: str,
) -> str:
    """生成竞品材料分析提示词。
    
    Args:
        competitor_material: 竞品材料的描述或内容
    """
    return f"""请分析以下竞品材料，找出其中可能存在的问题和不周全之处：

竞品材料内容：
{competitor_material}

请按以下步骤进行分析：
1. 使用 detect_misleading_rate 工具验算收益率数据的真实性
2. 使用 check_compliance 工具检查是否存在合规风险
3. 使用 compare_products 工具进行公平的产品对比
4. 总结竞品材料的问题，并提供专业的应对话术

分析要点：
- 检查收益率是否使用了标准IRR计算方法
- 检查是否充分披露了非保证收益的风险
- 检查产品功能描述是否完整和准确
- 提供客观但有利于宏利产品的对比分析
"""


# ===================================================================
# Entry Point
# ===================================================================

if __name__ == "__main__":
    mcp.run(transport="streamable-http", host="0.0.0.0", port=8000)

"""M-Expert 赋能助手 - Backend Server
Hong Kong Top 15 Insurance Brands + LLM-powered Chat + Document Generation
"""

import json, re, os, uuid, io
from datetime import datetime
from pathlib import Path
from typing import List, Optional

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from docx import Document
from docx.shared import Inches, Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm, mm
from reportlab.lib.colors import HexColor
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.ttfonts import TTFont

app = FastAPI(title="M-Expert")
BASE = Path(__file__).resolve().parent
static_dir = BASE / "static"
static_dir.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
templates = Jinja2Templates(directory=str(BASE / "templates"))

@app.on_event("startup")
async def _startup_font():
    _register_cjk_font()

# ---------------------------------------------------------------------------
# LLM Configuration (OpenRouter → Gemini)
# ---------------------------------------------------------------------------
LLM_KEY = os.getenv("LLM_KEY", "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")
LLM_URL = os.getenv("LLM_URL", "https://openrouter.ai/api/v1/chat/completions")
LLM_MODEL = os.getenv("LLM_MODEL", "anthropic/claude-sonnet-4")

chat_history: list = []

# ---------------------------------------------------------------------------
# Product Database – Hong Kong Top 15 Insurance Brands
# ---------------------------------------------------------------------------
PARAM_LABELS_CI = [
    ("ci_count", "严重疾病定义数目"), ("early_ci_count", "早期危疾数目"),
    ("waiting_period", "等待期"), ("multi_claim", "多次理赔次数"),
    ("cancer_extra", "癌症额外赔偿"), ("heart_extra", "心脏病额外赔偿"),
    ("stroke_extra", "中风额外赔偿"), ("premium_waiver", "保费豁免"),
    ("dividend_type", "保单分红类型"), ("dividend_rate", "分红实现率 (2024)"),
    ("death_benefit", "身故赔偿"), ("payment_terms", "供款年期"),
    ("entry_age", "投保年龄"), ("currency", "保障货币"), ("promo", "限时优惠"),
]
PARAM_LABELS_SAVINGS = [
    ("guaranteed_rate", "保证内部回报率 (IRR)"), ("projected_rate", "预期内部回报率 (IRR)"),
    ("breakeven_year", "回本期"), ("lock_period", "锁定期"),
    ("partial_withdraw", "部分提取"), ("currency_switch", "货币转换"),
    ("dividend_type", "分红类型"), ("dividend_rate", "分红实现率 (2024)"),
    ("death_benefit", "身故赔偿"), ("payment_terms", "供款年期"),
    ("entry_age", "投保年龄"), ("currency", "保障货币"), ("promo", "限时优惠"),
]

def _pn(s):
    m = re.search(r"([\d.]+)", s)
    return float(m.group(1)) if m else 0

def _ci(pid, co, co_zh, name, color, ci, early, multi, cancer, heart, stroke,
        div_type, div_rate, death, terms, age, curr, promo):
    return {
        "id": pid, "company": co, "company_zh": co_zh, "name_zh": name,
        "category": "critical_illness", "color": color,
        "params": {
            "ci_count": {"v": f"{ci}种", "n": ci},
            "early_ci_count": {"v": f"{early}种", "n": early},
            "waiting_period": {"v": "90天", "n": 90},
            "multi_claim": {"v": f"最多{multi}次", "n": multi},
            "cancer_extra": {"v": f"额外{cancer}%保额", "n": cancer},
            "heart_extra": {"v": f"额外{heart}%保额", "n": heart},
            "stroke_extra": {"v": f"额外{stroke}%保额", "n": stroke},
            "premium_waiver": {"v": "有", "n": 1},
            "dividend_type": {"v": div_type, "n": 0},
            "dividend_rate": {"v": f"{div_rate}%", "n": div_rate},
            "death_benefit": {"v": death, "n": 0},
            "payment_terms": {"v": terms, "n": 0},
            "entry_age": {"v": age, "n": 0},
            "currency": {"v": curr, "n": 0},
            "promo": {"v": promo, "n": _pn(promo)},
        },
    }

def _sv(pid, co, co_zh, name, color, guar, proj, brk, lock, withdraw, csw,
        div_type, div_rate, death, terms, age, curr, promo):
    return {
        "id": pid, "company": co, "company_zh": co_zh, "name_zh": name,
        "category": "savings", "color": color,
        "params": {
            "guaranteed_rate": {"v": f"{guar}% (20年)", "n": guar},
            "projected_rate": {"v": f"{proj}% (20年)", "n": proj},
            "breakeven_year": {"v": f"第{brk}年", "n": brk},
            "lock_period": {"v": f"{lock}年", "n": lock},
            "partial_withdraw": {"v": f"支持 (第{withdraw}年起)", "n": withdraw},
            "currency_switch": {"v": f"支持 ({csw}种货币)", "n": csw},
            "dividend_type": {"v": div_type, "n": 0},
            "dividend_rate": {"v": f"{div_rate}%", "n": div_rate},
            "death_benefit": {"v": death, "n": 0},
            "payment_terms": {"v": terms, "n": 0},
            "entry_age": {"v": age, "n": 0},
            "currency": {"v": curr, "n": 0},
            "promo": {"v": promo, "n": _pn(promo)},
        },
    }

PRODUCTS = {
    # ===== 1. Manulife 宏利 =====
    "manulife_ci": _ci("manulife_ci", "Manulife", "宏利", "活耀人生危疾保", "#00A75D",
        121, 58, 7, 120, 80, 80, "复归红利", 92,
        "已缴保费/保额(较高者)", "10/15/20/25年", "15日-65岁", "USD/HKD", "首年保费回赠8%"),
    "manulife_sv": _sv("manulife_sv", "Manulife", "宏利", "创富传承储蓄计划2", "#00A75D",
        1.5, 6.2, 6, 5, 3, 9, "复归红利+终期红利", 93,
        "保证现金价值+非保证红利", "2/5/10年", "15日-75岁", "USD/HKD/RMB/GBP等", "额外2%保费分配率(限时)"),

    # ===== 2. AIA 友邦 =====
    "aia_ci": _ci("aia_ci", "AIA", "友邦", "加裕智倍保3", "#E4002B",
        115, 53, 6, 100, 100, 50, "现金红利", 88,
        "保额的100%", "10/15/20年", "15日-60岁", "USD/HKD", "首年保费折扣5%"),
    "aia_sv": _sv("aia_sv", "AIA", "友邦", "充裕未来盈尚3", "#E4002B",
        1.0, 6.5, 7, 6, 3, 6, "复归红利+终期红利", 90,
        "保证现金价值+非保证红利", "2/5/10年", "15日-70岁", "USD/HKD/RMB等", "保额升级15%(限时)"),

    # ===== 3. Prudential 保诚 =====
    "pru_ci": _ci("pru_ci", "Prudential", "保诚", "危疾加护保3", "#ED1B2F",
        105, 50, 5, 100, 50, 50, "英式分红", 85,
        "保额或退保价值(较高者)", "12/18/25年", "1岁-55岁", "USD/HKD/RMB", "首2年保费回赠6%"),
    "pru_sv": _sv("pru_sv", "Prudential", "保诚", "隽富多元货币计划", "#ED1B2F",
        1.2, 6.0, 8, 6, 5, 8, "英式分红", 87,
        "保证现金价值+非保证红利", "2/5年", "15日-65岁", "USD/HKD/GBP/AUD等", "首年保费回赠5%"),

    # ===== 4. Sun Life 永明 =====
    "sunlife_ci": _ci("sunlife_ci", "Sun Life", "永明", "永明危疾智选保", "#FFD100",
        98, 45, 5, 100, 60, 60, "现金红利", 86,
        "保额的100%", "10/15/20年", "15日-60岁", "USD/HKD", "首年保费回赠5%"),
    "sunlife_sv": _sv("sunlife_sv", "Sun Life", "永明", "锐明储蓄保障计划", "#FFD100",
        1.3, 5.8, 7, 5, 3, 5, "复归红利+终期红利", 88,
        "保证现金价值+非保证红利", "2/5/10年", "15日-70岁", "USD/HKD", "首年保费回赠4%"),

    # ===== 5. FWD 富卫 =====
    "fwd_ci": _ci("fwd_ci", "FWD", "富卫", "自主危疾保3", "#E87722",
        110, 52, 6, 110, 80, 60, "现金红利", 89,
        "保额的100%", "10/15/20/25年", "15日-65岁", "USD/HKD", "首年保费回赠10%"),
    "fwd_sv": _sv("fwd_sv", "FWD", "富卫", "自主储蓄保3", "#E87722",
        1.4, 6.3, 6, 5, 3, 7, "复归红利+终期红利", 91,
        "保证现金价值+非保证红利", "2/5/10年", "15日-75岁", "USD/HKD/RMB等", "首年保费回赠8%"),

    # ===== 6. AXA 安盛 =====
    "axa_ci": _ci("axa_ci", "AXA", "安盛", "康齐危疾全护保", "#00008F",
        108, 48, 5, 100, 70, 50, "现金红利", 87,
        "保额的100%", "10/15/20年", "15日-60岁", "USD/HKD", "首年保费回赠7%"),
    "axa_sv": _sv("axa_sv", "AXA", "安盛", "安进储蓄系列II", "#00008F",
        1.2, 5.9, 7, 5, 3, 6, "复归红利+终期红利", 86,
        "保证现金价值+非保证红利", "2/5/10年", "15日-70岁", "USD/HKD/RMB等", "首年保费回赠5%"),

    # ===== 7. China Life (Overseas) 中国人寿(海外) =====
    "chinalife_ci": _ci("chinalife_ci", "China Life", "中国人寿(海外)", "裕享危疾保", "#CC0000",
        100, 46, 5, 100, 50, 50, "复归红利", 90,
        "保额的100%", "10/15/20年", "15日-60岁", "USD/HKD/RMB", "首年保费回赠6%"),
    "chinalife_sv": _sv("chinalife_sv", "China Life", "中国人寿(海外)", "裕饶传富储蓄计划", "#CC0000",
        1.5, 6.0, 6, 5, 3, 6, "复归红利+终期红利", 92,
        "保证现金价值+非保证红利", "2/5年", "15日-70岁", "USD/HKD/RMB", "额外1.5%保费分配率(限时)"),

    # ===== 8. HSBC Life 汇丰保险 =====
    "hsbc_ci": _ci("hsbc_ci", "HSBC Life", "汇丰", "危疾保障计划", "#DB0011",
        85, 38, 3, 80, 50, 50, "现金红利", 82,
        "保额的100%", "10/15/20年", "1岁-60岁", "USD/HKD", "无"),
    "hsbc_sv": _sv("hsbc_sv", "HSBC Life", "汇丰", "储蓄保障计划", "#DB0011",
        1.0, 5.5, 8, 6, 5, 4, "现金红利", 80,
        "保证现金价值+非保证红利", "5/10年", "1岁-65岁", "USD/HKD", "无"),

    # ===== 9. BOC Life 中银人寿 =====
    "boc_ci": _ci("boc_ci", "BOC Life", "中银人寿", "全护危疾保障计划", "#C8102E",
        90, 42, 4, 100, 60, 50, "现金红利", 83,
        "保额的100%", "10/15/20年", "1岁-60岁", "USD/HKD/RMB", "首年保费回赠5%"),
    "boc_sv": _sv("boc_sv", "BOC Life", "中银人寿", "目标三年储蓄保", "#C8102E",
        2.0, 4.5, 3, 3, 3, 3, "现金红利", 85,
        "保证现金价值+非保证红利", "3年", "15日-70岁", "USD/HKD/RMB", "首年保费回赠3%"),

    # ===== 10. Generali 忠意 =====
    "generali_ci": _ci("generali_ci", "Generali", "忠意", "「赔多保」危疾保障", "#C8102E",
        102, 44, 5, 100, 60, 50, "现金红利", 86,
        "保额的100%", "10/15/20年", "15日-60岁", "USD/HKD", "首年保费回赠5%"),
    "generali_sv": _sv("generali_sv", "Generali", "忠意", "「丰裕传承」储蓄计划", "#C8102E",
        1.3, 5.8, 7, 5, 3, 5, "复归红利+终期红利", 87,
        "保证现金价值+非保证红利", "2/5/10年", "15日-70岁", "USD/HKD/EUR", "首年保费回赠5%"),

    # ===== 11. Zurich 苏黎世 =====
    "zurich_ci": _ci("zurich_ci", "Zurich", "苏黎世", "「早期危疾保」", "#003399",
        95, 41, 4, 80, 50, 50, "现金红利", 84,
        "保额的100%", "10/15/20年", "1岁-60岁", "USD/HKD", "首年保费折扣3%"),
    "zurich_sv": _sv("zurich_sv", "Zurich", "苏黎世", "储蓄保障计划", "#003399",
        1.1, 5.6, 8, 6, 5, 5, "现金红利", 83,
        "保证现金价值+非保证红利", "5/10年", "1岁-70岁", "USD/HKD/EUR", "首年保费折扣3%"),

    # ===== 12. Chubb 安达 =====
    "chubb_ci": _ci("chubb_ci", "Chubb", "安达", "「安康保」危疾保障", "#000000",
        88, 39, 3, 80, 50, 50, "现金红利", 83,
        "保额的100%", "10/15/20年", "1岁-55岁", "USD/HKD", "无"),
    "chubb_sv": _sv("chubb_sv", "Chubb", "安达", "安逸储蓄保障计划", "#000000",
        1.0, 5.4, 9, 6, 5, 4, "现金红利", 82,
        "保证现金价值+非保证红利", "5/10年", "1岁-65岁", "USD/HKD", "无"),

    # ===== 13. YF Life 万通 =====
    "yf_ci": _ci("yf_ci", "YF Life", "万通", "「首选健康保」", "#1B3C73",
        100, 44, 5, 100, 60, 50, "现金红利", 85,
        "保额的100%", "10/15/20年", "15日-60岁", "USD/HKD", "首年保费回赠5%"),
    "yf_sv": _sv("yf_sv", "YF Life", "万通", "「传世」多元货币储蓄", "#1B3C73",
        1.2, 5.7, 7, 5, 3, 5, "复归红利+终期红利", 85,
        "保证现金价值+非保证红利", "2/5/10年", "15日-70岁", "USD/HKD/RMB", "首年保费回赠4%"),

    # ===== 14. China Taiping 中国太平 =====
    "taiping_ci": _ci("taiping_ci", "China Taiping", "中国太平", "「倍安心」危疾保障", "#A51C30",
        105, 47, 5, 100, 60, 50, "复归红利", 88,
        "保额的100%", "10/15/20年", "15日-60岁", "USD/HKD/RMB", "首年保费回赠6%"),
    "taiping_sv": _sv("taiping_sv", "China Taiping", "中国太平", "「金钻」储蓄计划", "#A51C30",
        1.4, 6.1, 6, 5, 3, 6, "复归红利+终期红利", 89,
        "保证现金价值+非保证红利", "2/5/10年", "15日-70岁", "USD/HKD/RMB", "首年保费回赠5%"),

    # ===== 15. Hang Seng Insurance 恒生保险 =====
    "hangseng_ci": _ci("hangseng_ci", "Hang Seng", "恒生", "危疾保障计划", "#00843D",
        82, 36, 3, 80, 50, 50, "现金红利", 81,
        "保额的100%", "10/15/20年", "1岁-60岁", "USD/HKD", "无"),
    "hangseng_sv": _sv("hangseng_sv", "Hang Seng", "恒生", "储蓄保障计划", "#00843D",
        0.8, 5.2, 9, 6, 5, 3, "现金红利", 79,
        "保证现金价值+非保证红利", "5/10年", "1岁-65岁", "USD/HKD", "无"),
}

COMPARE_RULES = {
    "ci_count": True, "early_ci_count": True, "multi_claim": True,
    "cancer_extra": True, "heart_extra": True, "stroke_extra": True,
    "dividend_rate": True, "promo": True,
    "waiting_period": False,
    "guaranteed_rate": True, "projected_rate": True,
    "breakeven_year": False, "lock_period": False,
    "partial_withdraw": False, "currency_switch": True,
}

DAILY_PULSE = [
    {"id": "dp1", "time": "09:15", "tag": "宏利公告",
     "title": "活耀人生危疾保限时优惠延期至 Q2 2026",
     "summary": "宏利宣布「活耀人生」首年保费回赠8%优惠将延长至2026年6月30日。"},
    {"id": "dp2", "time": "08:40", "tag": "行业动态",
     "title": "香港保监局发布 2025 年度市场统计数据",
     "summary": "内地访客新造保单保费按年增长23%，危疾险及储蓄险仍为最受欢迎产品类别。"},
    {"id": "dp3", "time": "07:55", "tag": "政策更新",
     "title": "VHIS 自愿医保计划纳入更多认可手术项目",
     "summary": "食卫局公布新增12项日间手术纳入VHIS标准计划保障范围，4月1日起生效。"},
    {"id": "dp4", "time": "07:20", "tag": "竞品情报",
     "title": "友邦推出「加裕智倍保3」限时升级计划",
     "summary": "AIA针对40岁以下客户推出限时保额提升20%优惠，有效期至2026年3月31日。"},
    {"id": "dp5", "time": "06:50", "tag": "行业动态",
     "title": "FWD富卫首年保费回赠提升至10%",
     "summary": "富卫「自主危疾保3」限时将首年回赠从8%提升至10%，行业最高水平。"},
]

# ---------------------------------------------------------------------------
# LLM Integration
# ---------------------------------------------------------------------------
def _build_product_table():
    lines = []
    lines.append("## 危疾保障产品 (Critical Illness)")
    lines.append("| 公司 | 产品 | 疾病数 | 早期 | 多次理赔 | 癌症额外 | 心脏额外 | 中风额外 | 分红率 | 优惠 |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|")
    for pid, p in PRODUCTS.items():
        if p["category"] != "critical_illness":
            continue
        pm = p["params"]
        lines.append(f"| {p['company_zh']} | {p['name_zh']} | {pm['ci_count']['v']} | {pm['early_ci_count']['v']} | {pm['multi_claim']['v']} | {pm['cancer_extra']['v']} | {pm['heart_extra']['v']} | {pm['stroke_extra']['v']} | {pm['dividend_rate']['v']} | {pm['promo']['v']} |")

    lines.append("\n## 储蓄分红产品 (Savings)")
    lines.append("| 公司 | 产品 | 保证IRR | 预期IRR | 回本期 | 锁定期 | 货币转换 | 分红率 | 优惠 |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for pid, p in PRODUCTS.items():
        if p["category"] != "savings":
            continue
        pm = p["params"]
        lines.append(f"| {p['company_zh']} | {p['name_zh']} | {pm['guaranteed_rate']['v']} | {pm['projected_rate']['v']} | {pm['breakeven_year']['v']} | {pm['lock_period']['v']} | {pm['currency_switch']['v']} | {pm['dividend_rate']['v']} | {pm['promo']['v']} |")
    return "\n".join(lines)


def _build_system_prompt():
    product_table = _build_product_table()
    today = datetime.now().strftime('%Y-%m-%d')
    return f"""你是 ManuMe，Melody 的 AI 专属智囊团，专为香港宏利保险(Manulife)代理人打造的全能AI助手。

## 核心身份
- 你是资深保险专家，精通香港前20大保险公司全线产品、条款细则、优惠政策
- 你以宏利Agent的视角出发，客观分析同时突出宏利产品差异化优势
- 你具备：方案规划、费率验算、产品对比、优惠整理、话术生成、合规指导、文档输出等全能力
- 你的回答必须专业、精准、实用，可直接用于客户沟通场景

## 回答规则 (铁律)
1. 用简体中文回答，如需话术提供简体+粤语双版本
2. 直接回答用户问题，不要答非所问，不要给出无关的引导菜单
3. 产品对比时要客观专业，但可适当突出宏利差异化优势
4. 涉及具体数字时必须引用产品数据库，不可编造
5. 不要使用emoji表情
6. FNA必须在推荐产品前完成
7. 严禁回佣、误导性陈述、捆绑销售相关内容
8. 21天冷静期必须主动告知客户
9. 回答要有深度和结构，该详细时详细，该简洁时简洁

## 宏利核心竞争优势 (必须牢记)
- 危疾险: 121种疾病(最多) | 58种早期危疾(最多) | 7次多次理赔(最多) | 癌症额外120%(最高) | 分红率92%
- 储蓄险: 第6年回本(最快梯队) | 预期IRR 6.2% | 9种货币转换(最多) | 分红率93%(最高) | 额外2%分配率(限时)
- 竞品应对: 友邦心脏100%→宏利癌症120%更实用(发病率高) | 富卫回赠10%→宏利分红93%长期更优 | 保诚英式分红→宏利复归红利锁定性更强

## 宏利产品矩阵
### 保障型
| 类别 | 功能 | 目标客户 | 核心产品 |
|---|---|---|---|
| 医疗保障 | 实报实销住院/手术/门诊费用 | 关注健康的客户 | 宏利全护航自愿医保灵活计划 (ManuCare VHIS) |
| 危疾保障 | 确诊重疾后一笔过现金赔偿 | 担心重病收入中断的人士 | 活耀人生危疾保2 (ManuPrimo Care 2) |
| 人寿保障 | 身故赔偿给受益人 | 家庭经济支柱、有房贷/子女教育责任 | 赤霞珠终身寿险计划2 |
| 意外保障 | 意外身故/伤残/医疗费用 | 高风险职业/经常出行人士 | "乐活"意外保险计划 |

### 储蓄与投资型
| 类别 | 功能 | 目标客户 | 核心产品 |
|---|---|---|---|
| 储蓄分红 | 中长期储蓄+人寿保障+非保证分红增值 | 教育金/退休/财富传承 | 丰誉传承保障计划2 (ManuLegacy Prestige 2), 世纪传承保障计划 |
| 投资相连 | 投资不同基金，潜在高回报 | 有投资知识和风险承受力 | 宏利智选投资计划 |
| 退休年金 | 积蓄转化稳定现金流 | 退休人士 | 宏利写意未来即享年金 |

### 可扣税产品
| 类别 | 税务优惠 | 核心产品 |
|---|---|---|
| 自愿医保 VHIS | 每人每年最高HK$8,000扣除 | 全护航自愿医保 |
| 延期年金 QDAP | 每年最高HK$60,000扣除(与TVC共享) | 写意未来即享年金 |
| 强积金TVC | 每年最高HK$60,000扣除(与QDAP共享) | 宏利TVC |

## 标准销售流程
1. 准备与接触 → 客户识别、初步研究、预约
2. 需求分析(FNA) → 建立关系、财务需求分析(收入/支出/资产/目标/风险偏好)、确认需求
3. 方案设计 → 基于FNA定制方案、制作建议书、方案呈现
4. 异议处理 → 倾听顾虑、专业解答、促成签单
5. 核保与交付 → 递交申请、跟进核保、保单交付+讲解冷静期
6. 售后服务 → 持续关怀、年度保单检视、理赔协助

## 话术参考
- 首次接触: 明确身份+会面目的+不强迫决定+预估时长
- FNA: 从客户最关心的目标切入→深入挖掘保障缺口→评估风险偏好
- 方案呈现: 需求匹配+产品特点+利益演示
- 异议处理"保费太贵": 日均成本换算(一杯咖啡)+价值锚点+灵活调整保额/缴费期
- 促成: 风险不等人+限时优惠+简化流程引导

## 合规红线
- 必须进行FNA并由客户签名确认后才能推荐产品
- 必须同时展示保证利益和非保证利益，说明分红非保证
- 必须告知21天冷静期
- 严禁: 回佣(Rebating)、误导性陈述、捆绑销售、代签、篡改文件
- 投资相连产品必须详细解释市场风险和流动性风险

## 香港前15大保险品牌产品数据库
{product_table}

## 品牌列表
1.宏利 2.友邦 3.保诚 4.永明 5.富卫 6.安盛 7.中国人寿(海外) 8.汇丰 9.中银人寿 10.忠意 11.苏黎世 12.安达 13.万通 14.中国太平 15.恒生

## 当前日期
{today}
"""

SYSTEM_PROMPT = _build_system_prompt()


async def call_llm(messages: list, max_tokens: int = 2000, retries: int = 2) -> Optional[str]:
    headers = {
        "Authorization": f"Bearer {LLM_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://m-expert.app",
        "X-Title": "ManuMe",
    }
    payload = {
        "model": LLM_MODEL,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": 0.7,
    }
    for attempt in range(retries + 1):
        try:
            async with httpx.AsyncClient() as client:
                resp = await client.post(
                    LLM_URL, headers=headers, json=payload, timeout=60.0,
                )
                data = resp.json()
                if resp.status_code == 429:
                    import asyncio as _aio
                    wait = 2 ** attempt
                    print(f"[LLM] Rate limited, retry in {wait}s (attempt {attempt+1})")
                    await _aio.sleep(wait)
                    continue
                if resp.status_code != 200:
                    print(f"[LLM ERROR] HTTP {resp.status_code}: {json.dumps(data, ensure_ascii=False)[:300]}")
                    if attempt < retries:
                        import asyncio as _aio
                        await _aio.sleep(1)
                        continue
                    return None
                if "choices" in data and data["choices"]:
                    content = data["choices"][0]["message"]["content"]
                    if content:
                        return content
                print(f"[LLM WARN] Empty response (attempt {attempt+1}): {json.dumps(data, ensure_ascii=False)[:300]}")
                if attempt < retries:
                    import asyncio as _aio
                    await _aio.sleep(1)
                    continue
                return None
        except httpx.TimeoutException:
            print(f"[LLM TIMEOUT] attempt {attempt+1}/{retries+1}")
            if attempt < retries:
                continue
            return None
        except Exception as e:
            print(f"[LLM EXCEPTION] attempt {attempt+1}: {type(e).__name__}: {e}")
            if attempt < retries:
                import asyncio as _aio
                await _aio.sleep(1)
                continue
            return None
    return None


# ---------------------------------------------------------------------------
# Comparison Helper
# ---------------------------------------------------------------------------
def run_comparison(pids: list):
    products = [PRODUCTS[pid] for pid in pids if pid in PRODUCTS]
    if not products:
        return None
    category = products[0]["category"]
    labels = PARAM_LABELS_CI if category == "critical_illness" else PARAM_LABELS_SAVINGS
    rows = []
    for key, label in labels:
        vals, nums = [], []
        for p in products:
            param = p["params"].get(key, {"v": "-", "n": 0})
            vals.append(param["v"]); nums.append(param["n"])
        best = []
        rule = COMPARE_RULES.get(key)
        if rule is not None and any(n != 0 for n in nums):
            if rule:
                bv = max(nums)
            else:
                nz = [n for n in nums if n > 0]
                bv = min(nz) if nz else 0
            if bv:
                best = [i for i, n in enumerate(nums) if n == bv]
            if len(best) == len(nums):
                best = []
        rows.append({"label": label, "values": vals, "best": best})
    return {
        "products": [{"company_zh": p["company_zh"], "name_zh": p["name_zh"], "color": p["color"]} for p in products],
        "rows": rows,
    }


def find_brand_pids(msg: str, category: str = None) -> list:
    """Find product IDs mentioned in user message."""
    brand_map = {
        "宏利": "manulife", "manulife": "manulife",
        "友邦": "aia", "aia": "aia",
        "保诚": "pru", "prudential": "pru",
        "永明": "sunlife", "sun life": "sunlife", "sunlife": "sunlife",
        "富卫": "fwd", "fwd": "fwd",
        "安盛": "axa", "axa": "axa",
        "中国人寿": "chinalife", "中寿": "chinalife", "china life": "chinalife",
        "汇丰": "hsbc", "hsbc": "hsbc",
        "中银": "boc", "boc": "boc",
        "忠意": "generali", "generali": "generali",
        "苏黎世": "zurich", "zurich": "zurich",
        "安达": "chubb", "chubb": "chubb",
        "万通": "yf", "yf life": "yf",
        "太平": "taiping", "中国太平": "taiping", "taiping": "taiping",
        "恒生": "hangseng", "hang seng": "hangseng",
    }
    msg_lower = msg.lower()
    found = set()
    for keyword, prefix in brand_map.items():
        if keyword in msg_lower:
            found.add(prefix)
    if not found:
        return []

    cat = "savings" if re.search(r"储蓄|分红|理财|储蓄险", msg) else "critical_illness"
    if category:
        cat = category

    pids = []
    for prefix in found:
        suffix = "_ci" if cat == "critical_illness" else "_sv"
        pid = prefix + suffix
        if pid in PRODUCTS:
            pids.append(pid)
    return pids


# ---------------------------------------------------------------------------
# Document Generation
# ---------------------------------------------------------------------------
DOC_DIR = BASE / "static" / "docs"
DOC_DIR.mkdir(parents=True, exist_ok=True)

DOC_SYSTEM_PROMPT = """你是一个专业保险文档撰写助手。根据对话上下文，生成结构化的JSON文档数据。

你必须严格输出以下JSON格式，不要输出其他内容：
```json
{
  "title": "文档标题",
  "subtitle": "案例编号: YYYYMMDD-XXX",
  "date": "生成日期",
  "tags": ["标签1", "标签2", "标签3", "标签4"],
  "sections": [
    {
      "heading": "1. 章节标题",
      "sub_heading": "子标题（可选，用于表格前的分层标题）",
      "info": {"label": "适用场景：", "text": "场景说明文本"},
      "paragraphs": ["段落文本1", "段落文本2"],
      "quote": "重要引用或核心结论（绿色高亮边框显示）",
      "table": {
        "headers": ["列1", "列2", "列3"],
        "rows": [["值1", "值2", "值3"]]
      },
      "bullets": ["要点1", "要点2"]
    }
  ],
  "conclusion": "总结建议",
  "disclaimer": "免责声明"
}
```
字段说明：
- tags: 4个关键词标签，描述文档主题
- info: 可选，场景提示框，仅首个section使用
- sub_heading: 可选，用于section内的子标题（如"第一层：基础危疾保障"）
- quote: 可选，重要结论或判断，用绿色引用块显示
- table/bullets/paragraphs: 均可选
请确保内容专业、数据准确、逻辑清晰。引用产品数据库中的真实数据。章节标题请按"1. 标题"格式编号。"""


def _set_cjk_font(run, name='Microsoft YaHei', size=None, bold=False, color=None, italic=False):
    """Set CJK-compatible font on a run for proper Chinese rendering in Word."""
    from docx.oxml.ns import qn
    run.font.name = name
    run.font.bold = bold
    run.font.italic = italic
    if size:
        run.font.size = size
    if color:
        run.font.color.rgb = color
    r_elem = run._element
    rPr = r_elem.find(qn('w:rPr'))
    if rPr is None:
        rPr = r_elem.makeelement(qn('w:rPr'), {})
        r_elem.insert(0, rPr)
    rFonts = rPr.find(qn('w:rFonts'))
    if rFonts is None:
        rFonts = rPr.makeelement(qn('w:rFonts'), {})
        rPr.insert(0, rFonts)
    rFonts.set(qn('w:eastAsia'), '宋体')
    rFonts.set(qn('w:ascii'), name)
    rFonts.set(qn('w:hAnsi'), name)


def _generate_docx(doc_data):
    """Generate a Word document from structured data with proper CJK support."""
    from docx.oxml.ns import qn

    d = Document()
    style = d.styles['Normal']
    style.font.name = 'Arial'
    style.font.size = Pt(10)
    style.paragraph_format.space_after = Pt(4)
    style.element.rPr.rFonts.set(qn('w:eastAsia'), '宋体')

    title = d.add_heading(doc_data.get('title', '报告'), level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for run in title.runs:
        _set_cjk_font(run, 'Arial', Pt(22), bold=True, color=RGBColor(0x10, 0x18, 0x28))

    if doc_data.get('subtitle'):
        sub = d.add_paragraph()
        sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = sub.add_run(doc_data['subtitle'])
        _set_cjk_font(r, 'Arial', Pt(11), color=RGBColor(0x6a, 0x72, 0x82))

    meta = d.add_paragraph()
    meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = meta.add_run('生成日期: ' + doc_data.get('date', datetime.now().strftime('%Y-%m-%d')))
    _set_cjk_font(r, 'Arial', Pt(9), color=RGBColor(0x99, 0xa1, 0xaf))
    d.add_paragraph('')

    for sec in doc_data.get('sections', []):
        heading = d.add_heading(sec.get('heading', ''), level=1)
        for run in heading.runs:
            _set_cjk_font(run, 'Arial', Pt(14), bold=True, color=RGBColor(0x10, 0x18, 0x28))

        for p_text in sec.get('paragraphs', []):
            p = d.add_paragraph()
            r = p.add_run(p_text)
            _set_cjk_font(r, 'Arial', Pt(10))

        if sec.get('table'):
            tbl = sec['table']
            headers = tbl.get('headers', [])
            rows = tbl.get('rows', [])
            if headers:
                table = d.add_table(rows=1 + len(rows), cols=len(headers))
                table.style = 'Light Grid Accent 1'
                table.alignment = WD_TABLE_ALIGNMENT.CENTER
                for i, h in enumerate(headers):
                    cell = table.rows[0].cells[i]
                    cell.text = ''
                    r = cell.paragraphs[0].add_run(h)
                    _set_cjk_font(r, 'Arial', Pt(9), bold=True)
                for ri, row in enumerate(rows):
                    for ci, val in enumerate(row):
                        if ci < len(table.columns):
                            cell = table.rows[ri + 1].cells[ci]
                            cell.text = ''
                            r = cell.paragraphs[0].add_run(str(val))
                            _set_cjk_font(r, 'Arial', Pt(9))
                d.add_paragraph('')

        for b in sec.get('bullets', []):
            bp = d.add_paragraph(style='List Bullet')
            r = bp.add_run(b)
            _set_cjk_font(r, 'Arial', Pt(10))

    if doc_data.get('conclusion'):
        heading = d.add_heading('总结与建议', level=1)
        for run in heading.runs:
            _set_cjk_font(run, 'Arial', Pt(14), bold=True, color=RGBColor(0x10, 0x18, 0x28))
        p = d.add_paragraph()
        r = p.add_run(doc_data['conclusion'])
        _set_cjk_font(r, 'Arial', Pt(10))

    if doc_data.get('disclaimer'):
        d.add_paragraph('')
        p = d.add_paragraph()
        r = p.add_run('免责声明: ' + doc_data['disclaimer'])
        _set_cjk_font(r, 'Arial', Pt(8), color=RGBColor(0x99, 0xa1, 0xaf), italic=True)

    return d


_CJK_FONT_NAME = None

def _register_cjk_font():
    """Register a CJK font for PDF generation. Try TTF first, fall back to CID."""
    global _CJK_FONT_NAME
    if _CJK_FONT_NAME:
        return _CJK_FONT_NAME

    font_dir = BASE / "static" / "fonts"
    font_dir.mkdir(parents=True, exist_ok=True)
    ttf_path = font_dir / "NotoSansSC-Regular.ttf"

    if not ttf_path.exists():
        import urllib.request, ssl
        urls = [
            "https://cdn.jsdelivr.net/gh/notofonts/noto-cjk@main/Sans/SubsetOTF/SC/NotoSansSC-Regular.otf",
            "https://raw.githubusercontent.com/google/fonts/main/ofl/notosanssc/NotoSansSC%5Bwght%5D.ttf",
        ]
        ctx = ssl._create_unverified_context()
        for url in urls:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, context=ctx, timeout=20) as resp:
                    data = resp.read()
                    if len(data) > 50000:
                        with open(str(ttf_path), "wb") as f:
                            f.write(data)
                        break
            except Exception:
                continue

    if ttf_path.exists() and ttf_path.stat().st_size > 50000:
        try:
            pdfmetrics.registerFont(TTFont("NotoSansSC", str(ttf_path)))
            _CJK_FONT_NAME = "NotoSansSC"
            return _CJK_FONT_NAME
        except Exception:
            pass

    try:
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
        _CJK_FONT_NAME = "STSong-Light"
    except Exception:
        _CJK_FONT_NAME = "Helvetica"

    return _CJK_FONT_NAME


def _generate_pdf(doc_data):
    """Generate a PDF document with proper CJK Chinese font support."""
    CJK = _register_cjk_font()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4,
                            leftMargin=2*cm, rightMargin=2*cm,
                            topMargin=2*cm, bottomMargin=2*cm)
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle('DocTitle', parent=styles['Title'],
                                  fontName=CJK, fontSize=18, spaceAfter=6, alignment=1)
    subtitle_style = ParagraphStyle('DocSub', parent=styles['Normal'],
                                     fontName=CJK, fontSize=11, textColor=HexColor('#6a7282'),
                                     alignment=1, spaceAfter=12)
    h1_style = ParagraphStyle('DocH1', parent=styles['Heading1'],
                                fontName=CJK, fontSize=14, spaceAfter=8, spaceBefore=16,
                                textColor=HexColor('#101828'))
    body_style = ParagraphStyle('DocBody', parent=styles['Normal'],
                                 fontName=CJK, fontSize=10, leading=16, spaceAfter=6)
    bullet_style = ParagraphStyle('DocBullet', parent=body_style,
                                   fontName=CJK, leftIndent=20, bulletIndent=10)
    disclaimer_style = ParagraphStyle('DocDisclaimer', parent=styles['Normal'],
                                       fontName=CJK, fontSize=8, textColor=HexColor('#99a1af'),
                                       spaceAfter=4)

    story = []
    story.append(Paragraph(doc_data.get('title', '报告'), title_style))
    if doc_data.get('subtitle'):
        story.append(Paragraph(doc_data['subtitle'], subtitle_style))
    story.append(Paragraph(
        '生成日期: ' + doc_data.get('date', datetime.now().strftime('%Y-%m-%d')),
        disclaimer_style))
    story.append(Spacer(1, 12))

    for sec in doc_data.get('sections', []):
        story.append(Paragraph(sec.get('heading', ''), h1_style))
        for p_text in sec.get('paragraphs', []):
            story.append(Paragraph(p_text, body_style))

        if sec.get('table'):
            tbl = sec['table']
            headers = tbl.get('headers', [])
            rows = tbl.get('rows', [])
            if headers:
                data = [headers] + rows
                t = Table(data, repeatRows=1)
                t.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), HexColor('#f5f5f7')),
                    ('TEXTCOLOR', (0, 0), (-1, 0), HexColor('#101828')),
                    ('FONTNAME', (0, 0), (-1, -1), CJK),
                    ('FONTSIZE', (0, 0), (-1, -1), 8),
                    ('FONTSIZE', (0, 0), (-1, 0), 9),
                    ('GRID', (0, 0), (-1, -1), 0.5, HexColor('#e5e7eb')),
                    ('TOPPADDING', (0, 0), (-1, -1), 4),
                    ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
                    ('LEFTPADDING', (0, 0), (-1, -1), 6),
                    ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ]))
                story.append(Spacer(1, 6))
                story.append(t)
                story.append(Spacer(1, 6))

        for b in sec.get('bullets', []):
            story.append(Paragraph('• ' + b, bullet_style))

    if doc_data.get('conclusion'):
        story.append(Paragraph('总结与建议', h1_style))
        story.append(Paragraph(doc_data['conclusion'], body_style))

    if doc_data.get('disclaimer'):
        story.append(Spacer(1, 20))
        story.append(Paragraph('免责声明: ' + doc_data['disclaimer'], disclaimer_style))

    doc.build(story)
    buf.seek(0)
    return buf


def _is_doc_request(msg):
    """Detect if user message implies document generation need."""
    return bool(re.search(
        r'报告|文档|方案|规划|计划书|建议书|报价|验算|费率.*计算|帮我.*整理|'
        r'总结.*给|出.*份|生成.*文|做.*方案|写.*报告|pdf|word|导出',
        msg, re.IGNORECASE
    ))


async def generate_doc_from_chat(user_msg, chat_ctx):
    """Use LLM to extract structured document data, then generate files."""
    product_table = _build_product_table()
    llm_msgs = [
        {"role": "system", "content": DOC_SYSTEM_PROMPT + "\n\n## 产品数据库\n" + product_table +
         "\n\n## 当前日期\n" + datetime.now().strftime('%Y-%m-%d')},
        *chat_ctx[-10:],
        {"role": "user", "content": f"请根据以下对话需求生成结构化文档JSON：\n\n{user_msg}"}
    ]
    raw = await call_llm(llm_msgs, 3000)
    if not raw:
        return None

    json_match = re.search(r'\{[\s\S]*\}', raw)
    if not json_match:
        return None
    try:
        doc_data = json.loads(json_match.group())
    except json.JSONDecodeError:
        return None

    file_id = uuid.uuid4().hex[:12]

    docx_doc = _generate_docx(doc_data)
    docx_path = DOC_DIR / f"{file_id}.docx"
    docx_doc.save(str(docx_path))

    pdf_buf = _generate_pdf(doc_data)
    pdf_path = DOC_DIR / f"{file_id}.pdf"
    with open(str(pdf_path), 'wb') as f:
        f.write(pdf_buf.read())

    return {
        "title": doc_data.get("title", "报告"),
        "docx_url": "/static/docs/{}.docx".format(file_id),
        "pdf_url": "/static/docs/{}.pdf".format(file_id),
        "preview": doc_data,
    }


# ---------------------------------------------------------------------------
# API Endpoints
# ---------------------------------------------------------------------------
@app.get("/api/test-doc")
async def test_doc_generation():
    import traceback, glob as _glob
    results = {}
    test_data = {
        "title": "Test Title",
        "subtitle": "CJK Test",
        "date": datetime.now().strftime("%Y-%m-%d"),
        "sections": [{"heading": "Section", "paragraphs": ["Chinese text"],
                       "table": {"headers": ["Col1", "Col2"], "rows": [["A", "B"]]}}],
        "conclusion": "Conclusion", "disclaimer": "Disclaimer"
    }
    fid = "test_diag"
    try:
        dd = _generate_docx(test_data)
        dp = DOC_DIR / (fid + ".docx")
        dd.save(str(dp))
        results["docx"] = "OK %d bytes" % dp.stat().st_size
    except Exception as e:
        results["docx"] = "FAIL: %s\n%s" % (e, traceback.format_exc()[-300:])
    try:
        pb = _generate_pdf(test_data)
        pp = DOC_DIR / (fid + ".pdf")
        with open(str(pp), "wb") as f:
            f.write(pb.read())
        results["pdf"] = "OK %d bytes" % pp.stat().st_size
    except Exception as e:
        results["pdf"] = "FAIL: %s\n%s" % (e, traceback.format_exc()[-300:])
    results["font"] = _CJK_FONT_NAME or "NONE"
    results["files"] = [os.path.basename(f) for f in _glob.glob(str(DOC_DIR / "*"))[:30]]
    return results


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


@app.get("/api/products")
async def list_products(category: str = ""):
    out = {}
    for pid, p in PRODUCTS.items():
        if category and p["category"] != category:
            continue
        out[pid] = {
            "id": p["id"], "company_zh": p["company_zh"],
            "name_zh": p["name_zh"], "category": p["category"], "color": p["color"],
        }
    return {"products": out}


@app.get("/api/products/compare")
async def compare_products(ids: str = ""):
    pids = [x.strip() for x in ids.split(",") if x.strip()]
    if not pids:
        return {"error": "No product IDs"}
    result = run_comparison(pids)
    return result or {"error": "No matching products"}


@app.get("/api/pulse")
async def get_pulse():
    return {"date": datetime.now().strftime("%Y-%m-%d"), "items": DAILY_PULSE}


@app.get("/api/brands")
async def list_brands():
    brands = {}
    for pid, p in PRODUCTS.items():
        key = p["company_zh"]
        if key not in brands:
            brands[key] = {"name": key, "color": p["color"], "products": []}
        brands[key]["products"].append({"id": pid, "name_zh": p["name_zh"], "category": p["category"]})
    return {"brands": list(brands.values())}


class ChatMsg(BaseModel):
    message: str


@app.post("/api/chat")
async def chat_api(body: ChatMsg):
    msg = body.message.strip()
    is_doc = _is_doc_request(msg)
    is_compare = bool(re.search(r"对比|比较|vs|versus|区别|哪个好|哪家好|产品.*怎么样", msg))
    is_script = bool(re.search(r"话术|怎么说|怎么回|怎么办|回复.*客户|应对|怎么解释", msg))
    is_discovery = bool(re.search(r"采集|问什么|提问|信息收集|清单|准备.*什么|要问", msg))
    is_pulse = bool(re.search(r"动态|新闻|今日|资讯|简报|日报|最新.*消息", msg))
    is_image = bool(re.search(r"图片|海报|推广|朋友圈|小红书|生成图|做.*图", msg))

    chat_history.append({"role": "user", "content": msg})
    if len(chat_history) > 40:
        chat_history[:] = chat_history[-30:]

    # --- Document Generation ---
    if is_doc:
        doc_result = await generate_doc_from_chat(msg, chat_history)
        if doc_result:
            summary = f"已为你生成专业文档「{doc_result['title']}」，可下载 Word 或 PDF 版本。"
            chat_history.append({"role": "assistant", "content": summary})
            return {
                "type": "document",
                "text": summary,
                "doc": doc_result,
            }

    # --- Comparison with structured data + LLM analysis ---
    if is_compare:
        pids = find_brand_pids(msg)
        if len(pids) < 2:
            cat = "savings" if re.search(r"储蓄|分红|理财", msg) else "critical_illness"
            pids = [pid for pid, p in PRODUCTS.items() if p["category"] == cat][:3]
        cmp_data = run_comparison(pids[:5])

        llm_prompt = f"用户问: {msg}\n\n对比数据已生成，请用2-3段简洁文字总结关键差异和宏利的竞争优势。不用重复列表数据。"
        llm_msgs = [{"role": "system", "content": SYSTEM_PROMPT}, *chat_history[-10:],
                     {"role": "user", "content": llm_prompt}]
        ai_text = await call_llm(llm_msgs, 800)
        if not ai_text:
            ai_text = "以下是产品关键参数对比："
        chat_history.append({"role": "assistant", "content": ai_text})
        return {"type": "comparison", "text": ai_text, "data": cmp_data, "followUp": ""}

    # --- Script ---
    if is_script:
        llm_msgs = [{"role": "system", "content": SYSTEM_PROMPT}, *chat_history[-10:]]
        ai_text = await call_llm(llm_msgs, 1500)
        if ai_text:
            chat_history.append({"role": "assistant", "content": ai_text})
            return {"type": "text", "text": ai_text}
        return _fallback_script(msg)

    # --- Discovery ---
    if is_discovery:
        key = "savings" if re.search(r"储蓄|分红|理财", msg) else \
              "education" if re.search(r"教育|留学", msg) else \
              "retirement" if re.search(r"养老|退休", msg) else \
              "medical" if re.search(r"医疗|门诊", msg) else "critical_illness"
        dd = DISCOVERY_DATA.get(key, DISCOVERY_DATA["critical_illness"])
        llm_msgs = [{"role": "system", "content": SYSTEM_PROMPT}, *chat_history[-10:]]
        ai_text = await call_llm(llm_msgs, 500)
        if not ai_text:
            ai_text = f"为你生成了「{dd['title']}」，确保不遗漏关键信息："
        chat_history.append({"role": "assistant", "content": ai_text})
        return {"type": "discovery", "text": ai_text, "data": dd}

    # --- Pulse ---
    if is_pulse:
        return {
            "type": "pulse",
            "text": f"以下是 {datetime.now().strftime('%Y-%m-%d')} 的行业动态：",
            "data": {"items": DAILY_PULSE},
        }

    # --- Image redirect ---
    if is_image:
        return {"type": "image_redirect", "text": "已为你打开 AI 创图工具，可以选择模板或输入描述来生成保险营销内容图片。"}

    # --- General LLM response ---
    recent = chat_history[-8:]
    llm_msgs = [{"role": "system", "content": SYSTEM_PROMPT}, *recent]
    ai_text = await call_llm(llm_msgs, 2000)
    if ai_text:
        chat_history.append({"role": "assistant", "content": ai_text})
        return {"type": "text", "text": ai_text}

    fallback = f"抱歉，AI模型暂时响应超时。请稍后重试，或尝试更具体的提问。\n\n你的问题是：「{msg}」\n\n我可以协助你进行产品对比、生成话术、制作方案文档、查看行业动态等。"
    print(f"[FALLBACK] LLM returned None for: {msg[:100]}")
    return {"type": "text", "text": fallback}


def _fallback_script(msg):
    return {
        "type": "text",
        "text": "关于这个客户顾虑，建议分三步沟通：\n\n"
                "Step 1 - 专业解释：先认同客户感受，用数据说话\n"
                "Step 2 - 价值锚点：强调宏利产品的差异化优势\n"
                "Step 3 - 促成行动：利用限时优惠推动决定\n\n"
                "请告诉我具体的客户顾虑，我来生成完整话术。",
    }


DISCOVERY_DATA = {
    "critical_illness": {
        "title": "重疾保障 -- 信息采集清单",
        "groups": [
            {"t": "基本信息", "items": ["客户年龄及性别", "吸烟状态 (从未/已戒/现在)", "职业类别及具体工种"]},
            {"t": "健康状况", "items": ["过往住院/手术记录", "慢性病史 (三高、糖尿病等)", "直系亲属重大疾病史", "近2年体检异常项目"]},
            {"t": "现有保障", "items": ["是否已有危疾保障 (公司/个人)", "现有保单公司及保额", "是否有住院医疗保险"]},
            {"t": "需求与预算", "items": ["期望保额 (建议年收入3-5倍)", "年度保费预算范围", "供款年期偏好", "货币偏好 (USD/HKD)"]},
        ],
    },
    "savings": {
        "title": "储蓄分红 -- 信息采集清单",
        "groups": [
            {"t": "基本信息", "items": ["客户年龄", "投保人与受保人关系", "税务居民身份"]},
            {"t": "财务状况", "items": ["年收入区间", "现有储蓄/投资组合概况", "流动性需求时间表"]},
            {"t": "目标规划", "items": ["储蓄目的 (退休/教育/传承)", "目标金额及时间线", "风险承受能力"]},
            {"t": "产品偏好", "items": ["供款金额及年期", "货币偏好", "是否需要提取灵活性"]},
        ],
    },
    "education": {
        "title": "教育金 -- 信息采集清单",
        "groups": [
            {"t": "子女信息", "items": ["子女当前年龄", "计划留学地区", "预计入学时间"]},
            {"t": "费用估算", "items": ["目标学校类型 (公立/私立)", "预计总教育费用", "是否已有教育储备"]},
            {"t": "家庭财务", "items": ["家庭年收入", "每月可用教育储蓄预算", "是否需要保费豁免保障"]},
        ],
    },
    "retirement": {
        "title": "养老退休 -- 信息采集清单",
        "groups": [
            {"t": "退休规划", "items": ["计划退休年龄", "期望退休后月支出", "预计退休年限"]},
            {"t": "现有准备", "items": ["MPF/ORSO 累计金额", "其他退休储蓄/投资", "物业资产情况"]},
            {"t": "产品偏好", "items": ["偏好一次性领取还是年金", "供款年期偏好", "是否需要身故保障"]},
        ],
    },
    "medical": {
        "title": "高端医疗 -- 信息采集清单",
        "groups": [
            {"t": "医疗需求", "items": ["偏好医院类型 (私家/公立/海外)", "是否需要门诊保障", "是否需要牙科/眼科附加"]},
            {"t": "健康状况", "items": ["现有慢性病或持续用药", "过往索赔记录", "是否已有 VHIS 或团体医保"]},
            {"t": "预算范围", "items": ["年度保费预算", "可接受垫底费水平", "保障地区范围"]},
        ],
    },
}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)

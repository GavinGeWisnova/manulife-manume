# 保险行业垂直MCP服务器 (Insurance Industry MCP Server)

这是一个为香港和中国内地保险行业设计的垂直领域MCP（Model Context Protocol）服务器。它将复杂的保险产品数据、计算逻辑和合规要求封装成一系列标准化的工具，供大型语言模型（LLM）或AI Agent调用，从而使其具备专业的保险顾问能力。

该项目基于 **FastMCP v3** 构建，可轻松实现云端部署，供团队或多个Agent使用。

## 功能特性

服务器提供了10个核心工具，覆盖了保险顾问日常工作的主要环节：

| 工具名称 | 功能描述 |
| :--- | :--- |
| `search_insurance_products` | **产品搜索**：按关键词、公司、类别、市场筛选保险产品。 |
| `get_product_irr_data` | **收益查询**：获取指定产品的IRR（内部回报率）和现金价值数据。 |
| `calculate_premium_discount` | **优惠计算**：精确计算保费折扣和预缴利息总额。 |
| `compare_products` | **竞品对比**：横向对比多款产品的收益、特性和回本年期。 |
| `check_compliance` | **合规检查**：自动审查销售话术，识别潜在的误导性陈述和合规风险。 |
| `convert_currency` | **汇率换算**：实时换算美元、港币、人民币等主要货币。 |
| `query_regulatory_info` | **监管查询**：查询香港保监局和国家金融监督管理总局的最新规定。 |
| `calculate_irr` | **通用IRR计算器**：验算任何投资方案的真实年化回报率。 |
| `detect_misleading_rate` | **误导性收益率检测**：反向工程，识别竞品材料中夸大的收益率。 |
| `compare_promotions` | **优惠对比**：横向对比不同产品的限时推广优惠。 |

此外，服务器还提供了3个知识库资源和2个预设提示词模板，方便快速调用。

## 技术架构

- **框架**: [FastMCP v3](https://gofastmcp.com/)
- **语言**: Python 3.11
- **数据存储**: 本地JSON文件（易于更新和维护）
- **部署**: Docker & Docker Compose
- **核心依赖**: `fastmcp`, `httpx`, `uvicorn`

## 快速开始

### 1. 环境要求

- Docker
- Docker Compose

### 2. 启动服务器

在项目根目录下运行：

```bash
docker-compose up -d
```

服务器将在 `http://localhost:8000` 启动。

### 3. 测试服务器

你可以通过 `curl` 命令测试服务器是否正常运行：

```bash
# 初始化会话并获取Session ID
curl -i -X POST http://localhost:8000/mcp \
  -H "Content-Type: application/json" \
  -H "Accept: text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26"}}'

# 使用上一步获取的 mcp-session-id 调用工具
curl -X POST http://localhost:8000/mcp \
  -H "Content-Type: application/json" \
  -H "Accept: text/event-stream" \
  -H "Mcp-Session-Id: <YOUR_SESSION_ID>" \
  -d '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"search_insurance_products","arguments":{"company":"宏利"}}}'
```

### 4. 更新知识库

所有核心数据都存储在 `/data` 目录下的JSON文件中：

- `data/products/products.json`: 产品信息和收益数据
- `data/promotions/promotions.json`: 限时优惠信息
- `data/compliance/compliance_rules.json`: 合规规则

你可以直接修改这些文件，然后重启Docker容器即可生效：

```bash
docker-compose restart
```

## 如何与大语言模型集成

你可以将此MCP服务器的地址配置到任何支持MCP协议的Agent平台或LLM客户端中。Agent可以通过 `manus-mcp-cli` 或其他MCP客户端与此服务器交互。

**示例：使用 `manus-mcp-cli` 调用**

```bash
# 列出所有工具
manus-mcp-cli tool list --server http://localhost:8000

# 调用工具
manus-mcp-cli tool call search_insurance_products --server http://localhost:8000 --input '{"company": "保诚"}'
```

## 贡献

欢迎通过Pull Request贡献新的产品数据、优惠信息或合规规则。

规则。

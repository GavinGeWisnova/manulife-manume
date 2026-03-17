#!/bin/bash
# Insurance MCP Server 启动脚本
# 自动检测并启动 MCP 服务器

PORT=8000
LOG_FILE="/tmp/mcp-server.log"
PYTHON="/opt/miniconda3/bin/python"
SERVER_DIR="$(cd "$(dirname "$0")" && pwd)"

# 检查是否已在运行
if lsof -ti:$PORT >/dev/null 2>&1; then
    echo "[MCP] Server already running on port $PORT"
    exit 0
fi

# 启动服务器
cd "$SERVER_DIR"
nohup $PYTHON server.py > $LOG_FILE 2>&1 &
echo "[MCP] Server starting on port $PORT (PID: $!)"
sleep 2

# 验证启动
if lsof -ti:$PORT >/dev/null 2>&1; then
    echo "[MCP] Server started successfully"
else
    echo "[MCP] Failed to start, check $LOG_FILE"
    exit 1
fi

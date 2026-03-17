#!/bin/bash
pip3 install uvicorn fastapi httpx pydantic > /data/workspace/install_log.txt 2>&1
echo "pip_exit=$?" >> /data/workspace/install_log.txt
python3 -c "import uvicorn; print('uvicorn OK')" >> /data/workspace/install_log.txt 2>&1
python3 -c "import server; print('server OK')" >> /data/workspace/install_log.txt 2>&1

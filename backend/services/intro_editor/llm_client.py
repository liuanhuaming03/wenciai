"""LLM API 客户端 — 复用项目现有的 Volcengine / DeepSeek 配置"""
import json
import os
from openai import OpenAI

_client = None


def _get_client():
    """获取 OpenAI 客户端单例"""
    global _client
    if _client is None:
        api_key = os.getenv("VOLCENGINE_API_KEY", "")
        base_url = os.getenv("VOLCENGINE_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3")
        _client = OpenAI(api_key=api_key, base_url=base_url)
    return _client


def chat(messages: list[dict], temperature: float = 0.7, max_tokens: int = 4096) -> str:
    """调用 LLM 进行对话，返回文本"""
    client = _get_client()
    model = os.getenv("VOLCENGINE_MODEL", "deepseek-v3-2-251201")
    response = client.chat.completions.create(
        model=model,
        messages=messages,
        temperature=temperature,
        max_tokens=max_tokens,
    )
    return response.choices[0].message.content


def chat_json(messages: list[dict], temperature: float = 0.7, max_tokens: int = 4096) -> dict | list:
    """调用 LLM 并解析 JSON 响应"""
    result = chat(messages, temperature, max_tokens)

    # 尝试提取 JSON 块
    if "```json" in result:
        start = result.index("```json") + 7
        end = result.index("```", start)
        result = result[start:end].strip()
    elif "```" in result:
        start = result.index("```") + 3
        end = result.index("```", start)
        result = result[start:end].strip()

    return json.loads(result)

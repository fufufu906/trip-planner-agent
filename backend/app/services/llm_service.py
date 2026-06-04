"""LLM 服务模块 - 直接通过 httpx 调用 DashScope（绕过 langchain-openai 代理问题）"""
import os
import json
import time
import random
import ssl
import warnings
from typing import Any, List, Optional, Sequence, Dict
import httpx
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage, AIMessage, HumanMessage, SystemMessage
from langchain_core.outputs import ChatResult, ChatGeneration, ChatGenerationChunk
from langchain_core.messages import AIMessageChunk
from langchain_core.callbacks import CallbackManagerForLLMRun
from pydantic import Field
from ..config import get_settings

# 模块级共享客户端（避免 Pydantic 模型序列化问题）
_client: Optional[httpx.Client] = None

#管理一个全局共享的网络通道（避免重复创建）、支持强制刷新通道、以及配置高抗干扰的网络连接。
def _get_client(force_new: bool = False) -> httpx.Client:
    global _client
    if force_new:
        _client = None
    if _client is None:
        warnings.filterwarnings("ignore", message=".*Unverified HTTPS.*")
        _client = httpx.Client(verify=False, timeout=120.0)
    return _client


class DirectChatOpenAI(BaseChatModel):
    """使用共享的 httpx.Client 直接连接 OpenAI 可以绕过 langchain-openai 代理问题"""

    model: str = Field(default="qwen-plus")
    api_key: str = Field(default="")
    base_url: str = Field(default="https://dashscope.aliyuncs.com/compatible-mode/v1")
    temperature: float = Field(default=0.0)
    max_tokens: int = Field(default=4096)
    max_retries: int = Field(default=3)
    tools: Optional[List[Dict[str, Any]]] = Field(default=None)
    tool_choice: Optional[Any] = Field(default=None)

    #数据清洗与格式统一
    def _normalize_tool_calls(self, tool_calls: list) -> list:
        normalized = []
        for tc in tool_calls or []:
            try:
                if isinstance(tc, dict):
                    if "function" in tc:
                        func = tc.get("function", {})
                        name = func.get("name")
                        args = func.get("arguments", "{}")
                    else:
                        name = tc.get("name")
                        args = tc.get("args", "{}")
                    tc_id = tc.get("id", "")
                else:
                    name = getattr(tc, "name", None)
                    args = getattr(tc, "args", "{}")
                    tc_id = getattr(tc, "id", "")

                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except Exception:
                        args = {}

                if name:
                    normalized.append({"id": tc_id, "name": name, "args": args})
            except Exception:
                continue
        return normalized

    #给大模型挂载“工具外挂”（声明工具集）
    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> "DirectChatOpenAI":
        try:
            #导入 convert_to_openai_tool，能自动把你写在 tools.py 里的 @tool 函数或者是符合 Pydantic 规范的类
            from langchain_core.utils.function_calling import convert_to_openai_tool
            openai_tools = [convert_to_openai_tool(t) for t in tools]
        except Exception:
            openai_tools = []
            for t in tools:
                name = getattr(t, "name", getattr(t, "__name__", "tool"))
                description = getattr(t, "description", None) or (t.__doc__ or "")
                args_schema = getattr(t, "args_schema", None)
                if args_schema is not None:
                    try:
                        if hasattr(args_schema, "model_json_schema"):
                            parameters = args_schema.model_json_schema()
                        else:
                            parameters = args_schema.schema()
                    except Exception:
                        parameters = {"type": "object", "properties": {}}
                else:
                    parameters = {"type": "object", "properties": {}}
                openai_tools.append({
                    "type": "function",
                    "function": {
                        "name": name,
                        "description": description,
                        "parameters": parameters,
                    },
                })

        tool_choice = kwargs.get("tool_choice", "auto")
        try:
            return self.model_copy(update={"tools": openai_tools, "tool_choice": tool_choice})
        except Exception:
            return self.model_copy(update={"tools": openai_tools, "tool_choice": tool_choice})

    #：翻译消息格式、组装请求载荷（Payload）、执行带有“指数退避和抖动”的硬核网络请求、解析结果并优雅退避。
    def _generate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        openai_messages = []
        for msg in messages:
            if isinstance(msg, SystemMessage):
                openai_messages.append({"role": "system", "content": msg.content})
            elif isinstance(msg, HumanMessage):
                openai_messages.append({"role": "user", "content": msg.content})
            elif isinstance(msg, AIMessage):
                openai_messages.append({"role": "assistant", "content": msg.content})
            else:
                openai_messages.append({"role": "user", "content": str(msg.content)})

        payload = {
            "model": self.model,
            "messages": openai_messages,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }
        if self.tools:
            payload["tools"] = self.tools
            if self.tool_choice:
                payload["tool_choice"] = self.tool_choice

        total_chars = sum(len(m["content"]) for m in openai_messages)
        print(f"   [LLM] Sending {len(openai_messages)} msgs, {total_chars} chars")

        last_error = None
        for attempt in range(self.max_retries + 1):
            client = None
            try:
                # 每次尝试都创建一个新的客户端，以避免状态错误重用
                client = httpx.Client(verify=False, timeout=120.0)
                response = client.post(
                    f"{self.base_url}/chat/completions",
                    json=payload,
                    headers={"Authorization": f"Bearer {self.api_key}"},
                )
                response.raise_for_status()
                data = response.json()
                choice = data["choices"][0]
                content = choice["message"].get("content", "")
                tool_calls = self._normalize_tool_calls(choice["message"].get("tool_calls", []))
                client.close()
                return ChatResult(
                    generations=[ChatGeneration(message=AIMessage(content=content, tool_calls=tool_calls))],
                    llm_output=data,
                )
            except (httpx.RemoteProtocolError, httpx.ConnectError, ssl.SSLError) as e:
                last_error = e
                if attempt < self.max_retries:
                    base = (2 ** attempt) * 1.5
                    jitter = random.uniform(-0.2, 0.2) * base
                    wait = base + jitter
                    print(f"   [LLM] Retry {attempt+1}/{self.max_retries} in {wait:.1f}s (network error: {type(e).__name__})...")
                    time.sleep(wait)
            except Exception as e:
                last_error = e
                try:
                    if client is not None:
                        client.close()
                except Exception:
                    pass
                if attempt < self.max_retries:
                    base = (2 ** attempt) * 1.5
                    jitter = random.uniform(-0.2, 0.2) * base
                    wait = base + jitter
                    print(f"   [LLM] Retry {attempt+1}/{self.max_retries} in {wait:.1f}s (error: {type(e).__name__})...")
                    time.sleep(wait)

        # 所有重试次数已用尽 - 重置全局客户端以防止错误状态传播
        global _client
        _client = None
        raise last_error

    def _stream(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ):
        """流式输出 —— 通过 httpx.stream 对接 DashScope SSE 接口

        DashScope 兼容 OpenAI 格式的流式响应:
          data: {"choices":[{"delta":{"content":"..."},"index":0}]}
          data: [DONE]
        """
        openai_messages = []
        for msg in messages:
            if isinstance(msg, SystemMessage):
                openai_messages.append({"role": "system", "content": msg.content})
            elif isinstance(msg, HumanMessage):
                openai_messages.append({"role": "user", "content": msg.content})
            elif isinstance(msg, AIMessage):
                openai_messages.append({"role": "assistant", "content": msg.content})
            else:
                openai_messages.append({"role": "user", "content": str(msg.content)})

        payload = {
            "model": self.model,
            "messages": openai_messages,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "stream": True,
        }

        total_chars = sum(len(m["content"]) for m in openai_messages)
        print(f"   [LLM Stream] Sending {len(openai_messages)} msgs, {total_chars} chars")

        last_error = None
        for attempt in range(self.max_retries + 1):
            client = None
            try:
                client = httpx.Client(verify=False, timeout=300.0)
                with client.stream(
                    "POST",
                    f"{self.base_url}/chat/completions",
                    json=payload,
                    headers={"Authorization": f"Bearer {self.api_key}"},
                ) as response:
                    response.raise_for_status()
                    for line in response.iter_lines():
                        if not line or line.startswith(": "):
                            continue
                        if line.startswith("data: "):
                            data_str = line[6:]
                            if data_str.strip() == "[DONE]":
                                break
                            try:
                                data = json.loads(data_str)
                                choices = data.get("choices", [])
                                if choices:
                                    delta = choices[0].get("delta", {})
                                    content = delta.get("content") or ""
                                    if content:
                                        chunk = ChatGenerationChunk(
                                            message=AIMessageChunk(content=content)
                                        )
                                        if run_manager:
                                            run_manager.on_llm_new_token(content, chunk=chunk)
                                        yield chunk
                            except json.JSONDecodeError:
                                continue
                client.close()
                return  # stream completed successfully

            except (httpx.RemoteProtocolError, httpx.ConnectError, ssl.SSLError) as e:
                last_error = e
                if attempt < self.max_retries:
                    base = (2 ** attempt) * 1.5
                    wait = base + random.uniform(-0.2, 0.2) * base
                    print(f"   [LLM Stream] Retry {attempt+1}/{self.max_retries} in {wait:.1f}s ({type(e).__name__})...")
                    time.sleep(wait)
            except Exception as e:
                last_error = e
                try:
                    if client is not None:
                        client.close()
                except Exception:
                    pass
                if attempt < self.max_retries:
                    base = (2 ** attempt) * 1.5
                    wait = base + random.uniform(-0.2, 0.2) * base
                    print(f"   [LLM Stream] Retry {attempt+1}/{self.max_retries} in {wait:.1f}s ({type(e).__name__})...")
                    time.sleep(wait)

        global _client
        _client = None
        raise last_error

    @property
    def _llm_type(self) -> str:
        return "direct-chat-openai"


_llm_instance: Optional[DirectChatOpenAI] = None


def get_llm() -> DirectChatOpenAI:
    global _llm_instance
    if _llm_instance is None:
        os.environ["NO_PROXY"] = "*"

        settings = get_settings()
        api_key = os.getenv("LLM_API_KEY", "")
        base_url = os.getenv("LLM_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
        model = os.getenv("LLM_MODEL_ID", "qwen-plus")
        if not api_key:
            print("[WARN] LLM_API_KEY not configured")

        _llm_instance = DirectChatOpenAI(
            model=model,
            api_key=api_key,
            base_url=base_url,
            temperature=0.0,
            max_retries=3,
        )
        print(f"[OK] LLM service initialized (direct): {base_url} / {model}")
    return _llm_instance


def reset_llm() -> None:
    global _llm_instance
    _llm_instance = None

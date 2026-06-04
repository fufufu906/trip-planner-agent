"""RAG 长期记忆服务 —— ChromaDB 向量数据库 + LLM 结构化偏好提取

架构:
  1. ChromaDB PersistentClient → 本地持久化, 默认 embedding: all-MiniLM-L6-v2
  2. 基于 user_id 做元数据隔离 (Metadata Filtering), 不同用户数据严格隔离
  3. LLM 结构化输出提取偏好 → 内容哈希去重 → 自动 upsert 存入向量库

使用方式:
  - retrieve_preferences(user_id) → List[str]  检索用户长期偏好
  - extract_and_store_preferences(user_id, chat_history) → None  提取并异步存储
"""

import hashlib
import re
import threading
import time
from typing import List, Optional, Dict, Any
from typing import cast, Union

import chromadb
from chromadb.config import Settings as ChromaSettings
from langchain_core.messages import SystemMessage, HumanMessage
from pydantic import BaseModel, Field

# ==================== ChromaDB 客户端 (模块级单例 + 线程安全锁) ====================

_chroma_client: Optional[chromadb.PersistentClient] = None
_collection: Optional[Any] = None
_init_lock = threading.Lock()

COLLECTION_NAME = "user_travel_preferences"
CHROMA_PERSIST_DIR = "./chroma_db"

# 垃圾输入拦截: 最少有效中文字符数 + 明显的无意义模式
_MIN_MEANINGFUL_CHARS = 4  # 对话中至少要有 4 个中文字符才值得提取偏好
_GARBAGE_PATTERNS = [
    re.compile(r"^[哈哈呵嘿嗯哦噢]{2,}$"),      # 纯语气词
    re.compile(r"^[在吗嗯哦]{1,3}$"),            # 单句问候
    re.compile(r"^[.,!?;]+$"),              # 纯标点
]


def _get_collection():
    """获取或创建 ChromaDB collection (懒加载 + 线程安全双重检查锁)"""
    global _chroma_client, _collection
    if _collection is None:
        with _init_lock:
            if _collection is None:  # 双重检查
                _chroma_client = chromadb.PersistentClient(
                    path=CHROMA_PERSIST_DIR,
                    settings=ChromaSettings(anonymized_telemetry=False),
                )
                _collection = _chroma_client.get_or_create_collection(
                    name=COLLECTION_NAME,
                    metadata={"hnsw:space": "cosine"},
                )
                print(f"[OK] ChromaDB initialized: {CHROMA_PERSIST_DIR} / {COLLECTION_NAME}")
                print(f"    Collection docs: {_collection.count()}")
    return _collection


# ==================== LLM 结构化输出 Schema ====================

class ExtractedPreferences(BaseModel):
    """LLM 从对话中提取的用户偏好结构"""
    preferences: List[str] = Field(
        default_factory=list,
        description="提取的长期偏好列表。每条偏好应简洁明确，例如: '喜欢全季酒店'、'对海鲜过敏'、'偏好历史文化景点'",
    )


class PreferenceItem(BaseModel):
    """单条偏好记录的内部模型"""
    content: str = Field(..., description="偏好内容")
    category: str = Field(default="general", description="分类: accommodation/food/attraction/transport/general")
    confidence: str = Field(default="medium", description="置信度: high/medium/low")


# ==================== 偏好提取 Prompt ====================

PREFERENCE_EXTRACTION_PROMPT = """你是一个用户偏好分析专家。
你的任务是从用户的旅行规划对话中，提取可以长期复用的个人偏好。

**提取规则:**
1. 只提取明确的、长期有效的偏好 (如: 过敏信息、品牌偏好、旅行风格)
2. 不要提取临时的、一次性的要求 (如: 特定日期的需求)
3. 每条偏好应简洁明确，不超过20个字
4. 如果对话中没有明显的长期偏好，返回空列表

**提取示例:**
- "我对海鲜过敏" → ["对海鲜过敏"]
- "我每次出差都住全季" → ["喜欢全季酒店"]
- "我不喜欢跟团游, 喜欢自由行" → ["偏好自由行", "不喜欢跟团游"]
- "这次想去北京看看" → [] (临时需求, 不提取)
"""


# ==================== 公开 API ====================

def retrieve_preferences(user_id: str, top_k: int = 10) -> List[str]:
    """检索指定用户的长期偏好"""
    try:
        collection = _get_collection()
        results = collection.query(
            query_texts=["用户旅行偏好 住宿 餐饮 景点 交通"],
            where={"user_id": user_id},
            n_results=min(top_k, 50),
            include=["documents", "distances"],
        )

        if not results or not results.get("documents") or not results["documents"][0]:
            print(f"   [Memory] No preferences found for user '{user_id}'")
            return []

        prefs = []
        for doc, distance in zip(results["documents"][0], results["distances"][0]):
            if distance < 1.2:
                prefs.append(doc)

        print(f"   [Memory] Retrieved {len(prefs)} preferences for user '{user_id}'")
        return prefs

    except Exception as e:
        print(f"   [Memory ERR] retrieve_preferences failed: {type(e).__name__}: {e}")
        return []


def extract_and_store_preferences(
    user_id: str,
    chat_history: str,
    llm=None,
) -> List[str]:
    """从对话历史中提取偏好并存入向量数据库 (使用 LLM 结构化输出)"""
    if not chat_history or len(chat_history.strip()) < 10:
        return []

    # 垃圾输入拦截
    chinese_chars = len(re.findall(r'[一-鿿]', chat_history))
    if chinese_chars < _MIN_MEANINGFUL_CHARS:
        print(f"   [Memory] Skipped: only {chinese_chars} Chinese chars (min {_MIN_MEANINGFUL_CHARS})")
        return []

    meaningful_lines = []
    for line in chat_history.split("\n"):
        line_stripped = line.strip()
        if not line_stripped:
            continue
        is_garbage = any(pattern.match(line_stripped) for pattern in _GARBAGE_PATTERNS)
        if not is_garbage:
            meaningful_lines.append(line_stripped)

    if len(meaningful_lines) < 2:
        print(f"   [Memory] Skipped: only {len(meaningful_lines)} meaningful lines after garbage filter")
        return []

    # 懒加载 LLM
    if llm is None:
        from ..services.llm_service import get_llm as _get_llm
        llm = _get_llm()

    collection = _get_collection()

    try:
        # ==============================================================
        # 核心改造：原生结构化输出 (Structured Output)
        # ==============================================================

        # 1. 告诉 LLM：你必须给我返回符合 ExtractedPreferences 类结构的数据
        structured_llm = llm.with_structured_output(ExtractedPreferences)

        messages = [
            SystemMessage(content=PREFERENCE_EXTRACTION_PROMPT),
            HumanMessage(content=f"请从以下对话中提取用户的长期偏好:\n\n{chat_history}")
        ]

        # 2. 直接 invoke。此时返回的不再是 AIMessage 字符串，
        #    而是直接实例化好的 ExtractedPreferences 对象！
        parsed_result: Union[ExtractedPreferences, Dict[str, Any]] = structured_llm.invoke(messages)

        # 3. 兼容 dict/BaseModel 返回，保证类型检查通过
        if isinstance(parsed_result, dict):
            extracted = cast(List[str], parsed_result.get("preferences", []))
        else:
            extracted = parsed_result.preferences

        if not extracted:
            print(f"   [Memory] No preferences extracted for user '{user_id}'")
            return []

        # Step 2: 内容哈希去重 + 批量 upsert (逻辑不变)
        stored = _upsert_preferences(collection, user_id, extracted)

        print(f"   [Memory] Extracted {len(stored)} preferences for user '{user_id}': {stored}")
        return stored

    except Exception as e:
        print(f"   [Memory ERR] extract_and_store failed for user '{user_id}': {type(e).__name__}: {e}")
        return []


def _upsert_preferences(collection, user_id: str, preferences: List[str]) -> List[str]:
    """将偏好列表写入 ChromaDB (自动去重: 相同内容 → 相同 ID → upsert)"""
    stored = []
    timestamp = time.strftime("%Y-%m-%dT%H:%M:%S")

    for pref in preferences:
        doc_id = hashlib.md5(f"{user_id}:{pref}".encode("utf-8")).hexdigest()
        try:
            collection.upsert(
                documents=[pref],
                metadatas=[{
                    "user_id": user_id,
                    "category": _classify_category(pref),
                    "timestamp": timestamp,
                }],
                ids=[doc_id],
            )
            stored.append(pref)
        except Exception as e:
            print(f"   [Memory WARN] Failed to upsert preference '{pref}': {e}")

    return stored


def _classify_category(pref: str) -> str:
    """根据关键词粗粒度分类偏好"""
    pref_lower = pref.lower()
    if any(kw in pref_lower for kw in ["酒店", "住宿", "民宿", "青旅", "旅馆", "泳池", "全季", "如家", "希尔顿"]):
        return "accommodation"
    if any(kw in pref_lower for kw in ["海鲜", "过敏", "吃", "餐", "食", "辣", "甜", "素", "清真"]):
        return "food"
    if any(kw in pref_lower for kw in ["景点", "博物馆", "公园", "历史", "文化", "自然", "风景", "山", "海"]):
        return "attraction"
    if any(kw in pref_lower for kw in ["飞机", "火车", "高铁", "自驾", "地铁", "公交", "打车", "步行"]):
        return "transport"
    return "general"


def delete_user_preferences(user_id: str) -> int:
    """删除指定用户的所有偏好记录"""
    try:
        collection = _get_collection()
        results = collection.get(where={"user_id": user_id})
        if results and results.get("ids"):
            ids_to_delete = results["ids"]
            collection.delete(ids=ids_to_delete)
            print(f"   [Memory] Deleted {len(ids_to_delete)} preferences for user '{user_id}'")
            return len(ids_to_delete)
        return 0
    except Exception as e:
        print(f"   [Memory ERR] delete_user_preferences failed: {type(e).__name__}: {e}")
        return 0


def get_memory_stats() -> Dict[str, Any]:
    """获取记忆系统统计信息 (用于健康检查)"""
    try:
        collection = _get_collection()
        return {
            "total_documents": collection.count(),
            "collection_name": COLLECTION_NAME,
            "persist_directory": CHROMA_PERSIST_DIR,
            "status": "healthy",
        }
    except Exception as e:
        return {
            "status": "unhealthy",
            "error": str(e),
        }


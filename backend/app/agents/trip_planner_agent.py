"""Multi-agent trip planner —— LangGraph + 原生 Function Calling + 记忆系统

架构:
  attractions (LLM + tool) → weather (LLM + tool) → hotels (LLM + tool) → planner (LLM 合成)

记忆系统:
  短期记忆: MemorySaver checkpointer → 通过 thread_id 保持多轮对话上下文
  长期记忆: RAG (ChromaDB) → 注入 long_term_memory 字段到 System Prompt

每个搜索节点:
  1. llm.bind_tools([tool]) 挂载工具
  2. LLM 自主决定参数并调用工具
  3. 解析 response.tool_calls 执行本地函数
  4. 防御性分支: 无 tool_calls 时返回 response.content
  5. 返回结果同时更新 messages (用于短期记忆)
"""

import json
import math
import time
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
from typing_extensions import Annotated, TypedDict

from langchain_core.messages import SystemMessage, HumanMessage, AIMessage
from langchain_core.runnables import RunnableLambda
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages

from .tools import (
    search_attractions,
    search_hotels,
    get_weather,
    ATTRACTION_TOOLS,
    HOTEL_TOOLS,
    WEATHER_TOOLS,
)
from ..models.schemas import (
    TripRequest, TripPlan, DayPlan, Attraction, Meal,
    Location, Hotel, Budget
)
from ..services.llm_service import get_llm


# ==================== LangGraph State (含 memory 字段) ====================

class TripGraphState(TypedDict, total=False):
    """LangGraph 共享状态

    messages:  Annotated[list, add_messages] → 短期记忆
      - add_messages reducer 自动追加新消息 (而非覆盖)
      - 配合 MemorySaver checkpointer, 同一 thread_id 的多轮调用自动保持上下文

    long_term_memory: str → RAG 检索到的用户长期偏好
      - 由 API 层在调用前注入
      - Planner 节点将其拼入 System Prompt, 影响计划生成

    previous_plan_summary: str → 上一轮生成的计划摘要
      - 用于支持 "把第二天的公园换成商场" 这类增量修改请求
      - 在每轮 plan_trip 完成后由 _summarize_plan 生成
    """
    messages: Annotated[list, add_messages]
    request: Any
    long_term_memory: str
    previous_plan_summary: str
    attractions: str
    weather: str
    hotels: str
    final_plan: Any

# 滑动窗口: 保留最近 N 条消息, 超出部分压缩为摘要
MAX_MESSAGES = 20
SUMMARY_TRIGGER = 30  # 超过此数量时触发摘要压缩


# ==================== Agent Prompts ====================

ATTRACTION_AGENT_PROMPT = """你是专业的景点搜索专家。
你的任务是根据城市和用户偏好搜索合适的景点。
**重要纪律:** 你必须调用系统提供的搜索工具来获取真实的景点数据，绝不能凭空捏造景点名称、地址或经纬度。
"""

WEATHER_AGENT_PROMPT = """你是专业的天气查询专家。
你的任务是查询指定城市的天气信息。
**重要纪律:** 必须使用天气查询工具获取真实数据，绝不可猜测或伪造天气。
"""

HOTEL_AGENT_PROMPT = """你是专业的酒店搜索专家。
你的任务是根据城市和住宿偏好搜索合适的酒店。
**重要纪律:** 你必须使用酒店搜索工具获取真实的酒店数据，绝不能凭空捏造酒店名称、地址或价格。
"""

PLANNER_AGENT_PROMPT = """你是专业的旅行规划师。
你的任务是根据景点、天气、酒店信息，为用户生成详细的多日旅行计划。

**重要纪律:**
1. 必须基于提供的真实数据生成计划, 不得编造任何景点或酒店
2. 每天安排 2-3 个景点, 包含早中晚三餐
3. 坐标、地址必须使用搜索工具返回的真实数据, 不得修改

**长短期记忆冲突处理规则:**
1. 用户当前输入的明确要求是最高优先级 (当前意愿 > 历史偏好)
2. 长期偏好记忆 (长期�����好) 是参考性建议, 不是绝对命令
3. 如果当前输入与长期偏好存在矛盾: 以当前输入为准, 但在 overall_suggestions 中礼貌提醒
   例如: 长期偏好显示"海鲜过敏", 但用户当前想吃海鲜 → 按当前需求规划, 同时提醒用户注意
4. 如果用户要求修改已有计划 (如"把第二天的公园换成商场"):
   - 阅读"上一轮计划摘要"中的计划内容
   - 找到被引用的具体景点或酒店
   - 从新搜索的数据中找合适的替换项
   - 保持其他天行程不变, 只修改指定的部分

请返回以下 JSON 格式的旅行计划:
```json
{{
  "city": "城市名",
  "start_date": "YYYY-MM-DD",
  "end_date": "YYYY-MM-DD",
  "days": [
    {{
      "date": "YYYY-MM-DD",
      "day_index": 0,
      "description": "当日概述",
      "transportation": "交通方式",
      "accommodation": "住宿类型",
      "hotel": {{
        "name": "酒店名",
        "address": "地址",
        "location": {{"longitude": 116.397128, "latitude": 39.916527}},
        "price_range": "300-500 CNY",
        "rating": "4.5",
        "distance": "距景点距离",
        "type": "酒店类型",
        "estimated_cost": 400
      }},
      "attractions": [
        {{
          "name": "景点名",
          "address": "详细地址",
          "location": {{"longitude": 116.397128, "latitude": 39.916527}},
          "visit_duration": 120,
          "description": "景点描述",
          "category": "类别",
          "ticket_price": 60
        }}
      ],
      "meals": [
        {{"type": "breakfast", "name": "早餐", "description": "描述", "estimated_cost": 30}},
        {{"type": "lunch", "name": "午餐", "description": "描述", "estimated_cost": 50}},
        {{"type": "dinner", "name": "晚餐", "description": "描述", "estimated_cost": 80}}
      ]
    }}
  ],
  "weather_info": [
    {{
      "date": "YYYY-MM-DD",
      "day_weather": "晴",
      "night_weather": "多云",
      "day_temp": 25,
      "night_temp": 15,
      "wind_direction": "南风",
      "wind_power": "1-3级"
    }}
  ],
  "overall_suggestions": "旅行建议"
}}
```

**严格规则:**
1. 只使用提供的真实景点和酒店数据
2. 坐标必须与原始数据完全一致
3. 每天 2-3 个景点
4. 每天包含 breakfast/lunch/dinner 三餐
5. 只返回有效的 JSON, 不要包含任何解释文字
"""


# ==================== 工具调度 ====================

_TOOL_DISPATCH = {
    "search_attractions": search_attractions,
    "search_hotels": search_hotels,
    "get_weather": get_weather,
}


def _execute_tool_calls(response: Any) -> tuple:
    """解析 response.tool_calls 并执行本地工具函数

    防御性编程:
      - not response.tool_calls → 直接返回 response.content
      - tc 非 dict 格式 → 兼容 getattr 回退
      - 每个 tool_call 独立 try-except → 单个失败不影响其他
      - 工具执行异常 → 捕获并返回错误字符串, 绝不抛出中断程序

    Returns:
      (结果文本, AIMessage列表) — 结果给下游节点, AIMessage 用于短期记忆
    """
    results: List[str] = []
    response_messages: List[AIMessage] = []

    # 防御性分支: 大模型没有调用工具, 直接返回文本内容
    if not hasattr(response, "tool_calls") or not response.tool_calls:
        content = response.content if hasattr(response, "content") else str(response)
        msg = f"[Agent ��接回复] {content}"
        return msg, [response] if isinstance(response, AIMessage) else [AIMessage(content=content)]

    for tc in response.tool_calls:
        # 兼容 dict 和对象两种 tool_call 格式
        try:
            if isinstance(tc, dict):
                tool_name = tc.get("name", "unknown")
                tool_args = tc.get("args", {})
                tool_id = tc.get("id", "")
            else:
                tool_name = getattr(tc, "name", "unknown")
                tool_args = getattr(tc, "args", {})
                tool_id = getattr(tc, "id", "")
        except Exception:
            results.append("[错误] 无法解析 tool_call 格式, 跳过此调用")
            continue

        print(f"   [ToolCall] {tool_name}({tool_args})")

        tool_func = _TOOL_DISPATCH.get(tool_name)
        if tool_func is None:
            results.append(f"[错误] 未知工具: {tool_name}")
            continue

        try:
            result = tool_func.invoke(tool_args)
            result_str = str(result)
            results.append(result_str)
            # 记录 tool call 消息到短期记忆
            response_messages.append(AIMessage(
                content=f"已调用 {tool_name} 工具:\n{result_str[:500]}",
                tool_calls=[tc] if isinstance(tc, dict) else [],
            ))
        except Exception as e:
            err_msg = f"[工具执行异常] {tool_name}: {type(e).__name__}: {str(e)}"
            results.append(err_msg)
            response_messages.append(AIMessage(content=err_msg))

    final_text = "\n\n".join(results) if results else "[系统提示] ���能执行任何工具调用"
    return final_text, response_messages


def _build_search_message(request: TripRequest, long_term_memory: str = "", extra_context: str = "") -> str:
    """构建发送给 LLM 的搜索指令, 包含长期记忆上下文"""
    parts = [f"请搜索 {request.city} 的相关信息。"]

    if long_term_memory:
        parts.append(f"\n**用户长期偏好 (请优先考虑):**\n{long_term_memory}")

    parts.extend([
        f"\n偏好标签: {', '.join(request.preferences) if request.preferences else '无特殊偏好'}",
        f"住宿偏好: {request.accommodation}",
        f"交通方式: {request.transportation}",
    ])

    if extra_context:
        parts.append(extra_context)
    if request.free_text_input:
        parts.append(f"额外要求: {request.free_text_input}")

    return "\n".join(parts)


# ==================== LangGraph 节点函数 ====================

def node_search_attractions(state: TripGraphState) -> TripGraphState:
    """景点搜索点: LLM 自主决定关键词 → 调用 search_attractions 工具"""
    print("[Step 1] Searching attractions (LLM + Function Calling)...")
    request = state["request"]
    long_term_memory = state.get("long_term_memory", "")

    try:
        llm = get_llm()
        llm_with_tools = llm.bind_tools(ATTRACTION_TOOLS)

        messages = [
            SystemMessage(content=ATTRACTION_AGENT_PROMPT),
            HumanMessage(content=_build_search_message(
                request, long_term_memory,
                extra_context="请根据偏好标签和长期偏好选择合适的关键词调用 search_attractions 工具。"
            ))
        ]

        response = llm_with_tools.invoke(messages)
        attractions_text, response_msgs = _execute_tool_calls(response)
        print(f"   [OK] 景点搜索已完成({len(attractions_text)} chars)")
    except Exception as e:
        print(f"   [WARN] 景点节点失败：: {type(e).__name__}: {e}")
        attractions_text = f"[景点搜索失败] {type(e).__name__}: {str(e)}。请根据城市 '{request.city}' 和偏好手动推荐景点。"
        response_msgs = [AIMessage(content=attractions_text)]

    return {
        "attractions": attractions_text,
        "messages": [HumanMessage(content=_build_search_message(request, long_term_memory))] + response_msgs,
    }


def node_check_weather(state: TripGraphState) -> TripGraphState:
    """天气查询节点: LLM 调用 get_weather 工具"""
    print("[Step 2] Checking weather (LLM + Function Calling)...")
    request = state["request"]

    try:
        llm = get_llm()
        llm_with_tools = llm.bind_tools(WEATHER_TOOLS)

        messages = [
            SystemMessage(content=WEATHER_AGENT_PROMPT),
            HumanMessage(content=f"请查询 {request.city} 的天气信息。必须调用 get_weather 工具获取真实数据。")
        ]

        response = llm_with_tools.invoke(messages)
        weather_text, response_msgs = _execute_tool_calls(response)
        print(f"   [OK] Weather query completed ({len(weather_text)} chars)")
    except Exception as e:
        print(f"   [WARN] Weather node failed: {type(e).__name__}: {e}")
        weather_text = f"[天气查询失败] {type(e).__name__}: {str(e)}。请根据季节和城市 '{request.city}' 常识性推断天气。"
        response_msgs = [AIMessage(content=weather_text)]

    return {
        "weather": weather_text,
        "messages": response_msgs,
    }


def node_search_hotels(state: TripGraphState) -> TripGraphState:
    """酒店搜索节点: LLM 根据住宿偏好 + 长期记忆决定关键词 → 调用 search_hotels ��具"""
    print("[Step 3] Searching hotels (LLM + Function Calling)...")
    request = state["request"]
    long_term_memory = state.get("long_term_memory", "")

    try:
        llm = get_llm()
        llm_with_tools = llm.bind_tools(HOTEL_TOOLS)

        accommodation = request.accommodation
        hotel_hint = ""
        if "Economy" in accommodation or "budget" in accommodation.lower():
            hotel_hint = "请使用关键词 '经济型酒店' 或 '快捷酒店' 搜索。"
        elif "Luxury" in accommodation or "5-star" in accommodation:
            hotel_hint = "请使用关键词 '豪华酒店' 或 '五星级酒店' 搜索。"
        else:
            hotel_hint = "请使用关键词 '酒店' 搜索。"

        messages = [
            SystemMessage(content=HOTEL_AGENT_PROMPT),
            HumanMessage(content=_build_search_message(
                request, long_term_memory,
                extra_context=f"住宿偏好: {accommodation}。{hotel_hint}"
            ))
        ]

        response = llm_with_tools.invoke(messages)
        hotels_text, response_msgs = _execute_tool_calls(response)
        print(f"   [OK] Hotel search completed ({len(hotels_text)} chars)")
    except Exception as e:
        print(f"   [WARN] Hotel node failed: {type(e).__name__}: {e}")
        hotels_text = f"[酒店搜索失败] {type(e).__name__}: {str(e)}。请根据城市 '{request.city}' 和住宿偏好 '{request.accommodation}' 常识性推荐酒店。"
        response_msgs = [AIMessage(content=hotels_text)]

    return {
        "hotels": hotels_text,
        "messages": response_msgs,
    }


# ==================== 坐标清洗 ====================

def _sanitize_coord(value) -> float | None:
    """解析并校验单个坐标值, 拒绝 NaN/Infinity/None/无法解析的字符串。"""
    try:
        v = float(value) if value is not None else None
    except (TypeError, ValueError):
        return None
    if v is None or math.isnan(v) or math.isinf(v):
        return None
    return v


def _sanitize_plan_data(data: dict) -> dict:
    """遍历已解析的 plan JSON dict, 清洗所有 location 中的无效坐标。

    遇到无法修复的坐标时替换为 (0, 0) 使其通过 Pydantic 校验,
    同时避免 NaN 到达前端导致地图崩溃。
    """
    for day in data.get('days', []):
        # 景点坐标
        for attr in day.get('attractions', []):
            loc = attr.get('location', {})
            if isinstance(loc, dict):
                lng = _sanitize_coord(loc.get('longitude'))
                lat = _sanitize_coord(loc.get('latitude'))
                if lng is None or lat is None \
                   or not (-180.0 <= lng <= 180.0) \
                   or not (-90.0 <= lat <= 90.0):
                    attr['location'] = {'longitude': 0, 'latitude': 0}
                else:
                    attr['location'] = {'longitude': lng, 'latitude': lat}
        # 酒店坐标 (可选)
        hotel = day.get('hotel')
        if hotel and isinstance(hotel, dict):
            loc = hotel.get('location')
            if loc and isinstance(loc, dict):
                lng = _sanitize_coord(loc.get('longitude'))
                lat = _sanitize_coord(loc.get('latitude'))
                if lng is not None and lat is not None \
                   and -180.0 <= lng <= 180.0 and -90.0 <= lat <= 90.0:
                    hotel['location'] = {'longitude': lng, 'latitude': lat}
                else:
                    hotel['location'] = None
        # 餐饮坐标 (可选)
        for meal in day.get('meals', []):
            if isinstance(meal, dict):
                loc = meal.get('location')
                if loc and isinstance(loc, dict):
                    lng = _sanitize_coord(loc.get('longitude'))
                    lat = _sanitize_coord(loc.get('latitude'))
                    if lng is not None and lat is not None \
                       and -180.0 <= lng <= 180.0 and -90.0 <= lat <= 90.0:
                        meal['location'] = {'longitude': lng, 'latitude': lat}
                    else:
                        meal['location'] = None
    return data


def node_generate_plan(state: TripGraphState) -> TripGraphState:
    """计划生成节点: LLM 综合所有数据 + 长期记忆 + 历史计划上下文 → JSON 旅行计划"""
    print("[Step 4] Generating trip plan (LLM synthesis with memory)...")
    request = state["request"]
    long_term_memory = state.get("long_term_memory", "")
    previous_plan_summary = state.get("previous_plan_summary", "")
    llm = get_llm()

    # 构建增强版 System Prompt: 注入长期记忆
    planner_system = PLANNER_AGENT_PROMPT
    if long_term_memory:
        planner_system += (
            f"\n\n**用户的长期偏好 (参考, 非绝对命令):**\n{long_term_memory}\n"
            f"请优先考虑以上偏好, 但如果用户当前输入与之矛盾，以当前输入为准。"
        )

    user_query_parts = [f"""请基于以下真实数据生成详细的旅行计划:

**城市:** {request.city}
**日期:** {request.start_date} 至 {request.end_date} ({request.travel_days} 天)
**交通方式:** {request.transportation}
**住宿偏好:** {request.accommodation}
**偏好标签:** {', '.join(request.preferences) if request.preferences else '无'}"""]

    # 注入上一轮计划摘要 (支持增量修改)
    if previous_plan_summary:
        user_query_parts.append(f"""
**上一轮计划摘要 (供修改参考):**
{previous_plan_summary}
---
如果用户��前请求涉及对上述计划的修改 (如替换景点/酒店), 请只修改指定的部分,
保持其他天行程不变。""")

    user_query_parts.append(f"""
--- 景点数据 ---
{state['attractions']}

--- 天气数据 ---
{state['weather']}

--- 酒店数据 ---
{state['hotels']}

---
请严格按照要求生成 JSON 格式的 {request.travel_days} 天旅行计划。只返回 JSON, 不要解释。""")

    user_query = "\n".join(user_query_parts)

    if request.free_text_input:
        user_query += f"\n**额外要求:** {request.free_text_input}"

    total_chars = len(planner_system) + len(user_query)
    print(f"   Payload: ~{total_chars} chars (long-term: {len(long_term_memory)}, prev-plan: {len(previous_plan_summary)})")

    messages = [
        SystemMessage(content=planner_system),
        HumanMessage(content=user_query)
    ]

    try:
        response = llm.invoke(messages)
        content = response.content if hasattr(response, "content") else str(response)
        json_str = _extract_json(content)
        data = json.loads(json_str)
        data = _sanitize_plan_data(data)
        trip_plan = TripPlan(**data)
        print(f"   [OK] Plan generated ({len(content)} chars)")
        return {
            "final_plan": trip_plan,
            "messages": messages + [AIMessage(content=content)],
        }

    except Exception as e:
        import traceback
        print(f"   [ERR] Plan generation failed: {type(e).__name__}: {e}")
        traceback.print_exc()
        return {
            "final_plan": _create_fallback_plan(request),
            "messages": messages,
        }


def _extract_json(content: str) -> str:
    """从 LLM 响应中提取 JSON 字符串"""
    if "```json" in content:
        json_start = content.find("```json") + 7
        json_end = content.find("```", json_start)
        return content[json_start:json_end].strip()
    elif "```" in content:
        json_start = content.find("```") + 3
        json_end = content.find("```", json_start)
        return content[json_start:json_end].strip()
    elif "{" in content and "}" in content:
        json_start = content.find("{")
        json_end = content.rfind("}") + 1
        return content[json_start:json_end]
    else:
        raise ValueError("No JSON found in response")


# ==================== 兜底计划 ====================

def _create_fallback_plan(request: TripRequest) -> TripPlan:
    """纯本地构造的兜底计划, 确保任何异常下都能返回响"""
    try:
        start_date = datetime.strptime(request.start_date, "%Y-%m-%d")
    except (ValueError, TypeError):
        start_date = datetime.now()
        print(f"   [WARN] Invalid date format '{request.start_date}', using today as fallback")

    days = []
    for i in range(request.travel_days):
        current_date = start_date + timedelta(days=i)
        day_plan = DayPlan(
            date=current_date.strftime("%Y-%m-%d"),
            day_index=i,
            description=f"第 {i+1} 天",
            transportation=request.transportation,
            accommodation=request.accommodation,
            hotel=Hotel(
                name=f"{request.city} 推荐酒店",
                address=f"{request.city} 市中心",
                location=Location(longitude=120.15 + i * 0.01, latitude=30.28 + i * 0.01),
                price_range="300-500 CNY", rating="4.5",
                distance="市中心", type="经济型酒店", estimated_cost=400
            ),
            attractions=[
                Attraction(
                    name=f"{request.city} 景点 {j+1}",
                    address=f"{request.city}",
                    location=Location(longitude=120.15 + j * 0.01, latitude=30.28 + j * 0.01),
                    visit_duration=120,
                    description=f"{request.city} 著名景点",
                    category="景点"
                ) for j in range(2)
            ],
            meals=[
                Meal(type="breakfast", name=f"第{i+1}天早餐", description="当地早餐", estimated_cost=30),
                Meal(type="lunch", name=f"第{i+1}天午餐", description="午餐", estimated_cost=50),
                Meal(type="dinner", name=f"第{i+1}天晚餐", description="晚餐", estimated_cost=80)
            ]
        )
        days.append(day_plan)

    return TripPlan(
        city=request.city, start_date=request.start_date, end_date=request.end_date,
        days=days, weather_info=[],
        overall_suggestions=f"{request.city} {request.travel_days}日游。请提前确认景点开放时间。",
        budget=Budget(
            total_attractions=sum(attr.ticket_price for day in days for attr in day.attractions),
            total_hotels=sum(day.hotel.estimated_cost for day in days if day.hotel),
            total_meals=sum(sum(meal.estimated_cost for meal in day.meals) for day in days),
            total_transportation=request.travel_days * 50, total=0
        )
    )


# ==================== 消息/计划摘要工具 ====================

def _summarize_plan(plan: TripPlan) -> str:
    """将 TripPlan 对象压缩为一简洁的文本摘要 (用于 previous_plan_summary)"""
    if plan is None:
        return ""
    try:
        lines = [f"城市: {plan.city}, 日期: {plan.start_date} ~ {plan.end_date}"]
        for day in plan.days:
            day_label = f"第{day.day_index + 1}天 ({day.date})"
            hotel_str = ""
            if day.hotel:
                hotel_str = f" | 酒店: {day.hotel.name}"
            attr_names = [a.name for a in day.attractions[:3]]
            attrs_str = "、".join(attr_names) if attr_names else "无景点"
            lines.append(f"  {day_label}: {attrs_str}{hotel_str}")
        return "\n".join(lines)
    except Exception:
        return ""


def _summarize_messages(messages: list) -> str:
    """将旧消息列表压缩为一段简短的摘要文本"""
    if not messages:
        return ""
    try:
        snippets = []
        for msg in messages:
            if hasattr(msg, "content") and msg.content:
                text = str(msg.content)[:80].replace("\n", " ")
                if text.strip():
                    snippets.append(text.strip())
        if not snippets:
            return ""
        return " | ".join(snippets[:10])
    except Exception:
        return ""


# ==================== 构建 LangGraph (含 MemorySaver) ====================

_memory_saver: Optional[MemorySaver] = None


def _get_checkpointer() -> MemorySaver:
    """获取全MemorySaver 单例"""
    global _memory_saver
    if _memory_saver is None:
        _memory_saver = MemorySaver()#内存持久化检查点存盘器
        print("[OK] MemorySaver checkpointer initialized (short-term memory)")
    return _memory_saver


def _build_graph() -> Any:
    workflow = StateGraph(TripGraphState)  # type: ignore[arg-type]

    workflow.add_node("attractions", RunnableLambda(node_search_attractions))  # type: ignore[arg-type]
    workflow.add_node("weather", RunnableLambda(node_check_weather))  # type: ignore[arg-type]
    workflow.add_node("hotels", RunnableLambda(node_search_hotels))  # type: ignore[arg-type]
    workflow.add_node("planner", RunnableLambda(node_generate_plan))  # type: ignore[arg-type]

    workflow.add_edge(START, "attractions")
    workflow.add_edge("attractions", "weather")
    workflow.add_edge("weather", "hotels")
    workflow.add_edge("hotels", "planner")
    workflow.add_edge("planner", END)

    # 注入 MemorySaver → 启用短期记忆 (同一 thread_id 自动保持上下文)
    # interrupt_before=["planner"] → Human-in-the-loop: 在生成计划前暂停, 等待用户确认/��改
    return workflow.compile(
        checkpointer=_get_checkpointer(),
        interrupt_before=["planner"],
    )


_trip_app = None


# ==================== MultiAgentTripPlanner ====================

class MultiAgentTripPlanner:
    """多智能体旅行规划器 —— LangGraph + Function Calling + 双记忆系统

    短期记忆: MemorySaver checkpointer, 通过 thread_id (session_id) 保持多轮对话上下文
    长期记忆: RAG (ChromaDB), 由 API 层注入 long_term_memory 字段

    会话管理:
      - _session_registry: {thread_id: timestamp} → 追踪活跃会话
      - SESSION_TTL_SEC: 超过此时间的挂起状态自动过期
      - _active_threads: 正在执行的 thread_id 集合 → 防止并发篡改
    """

    SESSION_TTL_SEC = 1800  # 30 分钟: 挂起状态超时自动清理

    def __init__(self):
        global _trip_app
        if _trip_app is None:
            _trip_app = _build_graph()
        self.app: Any = _trip_app
        self._last_state: Optional[dict] = None
        self._session_registry: Dict[str, float] = {}  # thread_id → last_active_timestamp
        self._active_threads: set = set()  # 正在执行的 thread_id
        print("[OK] LangGraph多智能体系统已初始化 (Memory + Function Calling + Interactive)")
        print("   Pipeline: attractions → weather → hotels → planner (interrupt_before)")
        print("   Short-term memory: MemorySaver (thread_id)")
        print("   Long-term memory: RAG (ChromaDB,通过长时记忆字段注入)")
        print(f"   Session TTL: {self.SESSION_TTL_SEC}s")

    def plan_trip(
        self,
        request: TripRequest,
        user_id: str = "",
        session_id: str = "",
        long_term_memory: str = "",
    ) -> TripPlan:
        """执行旅行规划

        Args:
            request:         旅行请求 (城市、日期、偏好等)
            user_id:         用户 ID (用于长期记忆的检索和存储)
            session_id:      会话 ID → 映射为 LangGraph thread_id (短期记忆)
            long_term_memory: RAG 检索到的用户长期偏好文本

        Returns:
            TripPlan 对象
        """
        try:
            print(f"\n{'='*60}")
            print(f"[Start] LangGraph multi-agent trip planning (with memory)...")
            print(f"   City: {request.city} | Dates: {request.start_date} ~ {request.end_date} | Days: {request.travel_days}")
            print(f"   User: {user_id} | Session: {session_id}")
            print(f"   Long-term memory: {len(long_term_memory)} chars")

            # Step 0: 从 checkpointer 恢复上一轮状态, 提取 previous_plan_summary
            previous_plan_summary = ""
            if session_id:
                try:
                    config = {"configurable": {"thread_id": session_id}}
                    last_checkpoint = self.app.get_state(config)  # type: ignore[attr-defined]
                    if last_checkpoint and last_checkpoint.values:
                        prev_plan = last_checkpoint.values.get("final_plan")
                        if prev_plan:
                            previous_plan_summary = _summarize_plan(prev_plan)
                            print(f"   [Memory] Restored previous plan summary ({len(previous_plan_summary)} chars)")
                    # 滑动窗口: 检查消息数量, 超出则裁剪旧消息
                    if last_checkpoint and last_checkpoint.values:
                        msgs = last_checkpoint.values.get("messages", [])
                        if len(msgs) > SUMMARY_TRIGGER:
                            print(f"   [Memory] Message count {len(msgs)} > {SUMMARY_TRIGGER}, trimming to {MAX_MESSAGES}")
                            # 保留最近的消息, 旧消息压缩为一条摘要
                            kept = msgs[-MAX_MESSAGES:]
                            summary = _summarize_messages(msgs[:-MAX_MESSAGES])
                            if summary:
                                kept.insert(0, SystemMessage(content=f"[历史对话摘要] {summary}"))
                            # 通过更新 checkpoint 来裁剪 (invoke 时 merge)
                            trimmed_state = last_checkpoint.values.copy()
                            trimmed_state["messages"] = kept
                            self.app.update_state(config, trimmed_state)  # type: ignore[attr-defined]
                            print(f"   [Memory] Trimmed to {len(kept)} messages")
                except Exception as e:
                    print(f"   [WARN] Could not restore previous state: {e}")

            initial_state: TripGraphState = {
                "messages": [],
                "request": request,
                "long_term_memory": long_term_memory,
                "previous_plan_summary": previous_plan_summary,
                "attractions": "",
                "weather": "",
                "hotels": "",
                "final_plan": None,
            }

            config = {"configurable": {"thread_id": session_id or "default"}}

            final_state = self.app.invoke(initial_state, config)
            self._last_state = final_state  # 保存供 get_conversation_summary 使用

            plan = final_state.get("final_plan")
            if plan is None:
                print(f"   [WARN] Graph returned None plan, using fallback")
                return _create_fallback_plan(request)

            print(f"\n[OK] Trip plan generated!")
            return plan

        except Exception as e:
            print(f"[ERR] Trip planning failed: {str(e)}")
            import traceback
            traceback.print_exc()
            return _create_fallback_plan(request)

    def _register_session(self, thread_id: str) -> None:
        """记录会话活跃时间"""
        self._session_registry[thread_id] = time.monotonic()

    def _is_session_active(self, thread_id: str) -> bool:
        """检查 thread_id 是否正在执行 (防止并发篡改)"""
        return thread_id in self._active_threads

    def _validate_and_clean_resume_state(self, config: dict) -> tuple:
        """恢复前校验: 状态有效性 + 运行中保护 + 脏消息清理

        Returns:
          (is_valid, error_message_or_None)
        """
        last_state = self.app.get_state(config)  # type: ignore[attr-defined]
        if not last_state or not last_state.values:
            return False, "会话状态已过期或不存在"

        thread_id = config["configurable"]["thread_id"]

        # 检查 1: 图是否在运行中 (防止并发篡改)
        if self._is_session_active(thread_id):
            return False, "该会话正在行中, 无法并发恢复"

        # 检查 2: 图是否确实处于中断状态
        next_nodes = last_state.next  # tuple of pending node names
        if not next_nodes or "planner" not in next_nodes:
            # 图已完成或不在 planner 断点
            return False, f"会话未处于中断状态 (当前 next={next_nodes}), 无需恢复"

        # 检查 3: TTL 过期
        last_active = self._session_registry.get(thread_id, 0)
        if last_active and (time.monotonic() - last_active) > self.SESSION_TTL_SEC:
            self._session_registry.pop(thread_id, None)
            return False, f"会话已超时 ({self.SESSION_TTL_SEC}s), 请重新发起请求"

        # 检查 4: 清理上一轮 abort 留下的脏消息 (partial planner output)
        msgs = list(last_state.values.get("messages", []))
        if msgs:
            cutoff = len(msgs)
            for i in range(len(msgs) - 1, -1, -1):
                content = ""
                if hasattr(msgs[i], "content"):
                    content = str(msgs[i].content or "")
                # 如果消息包含旅行计划 JSON 片段 (planner 的 partial output), 标记截断点
                if '"city"' in content or '"days"' in content or '"start_date"' in content:
                    # 向前找对应的 SystemMessage (planner prompt)
                    for j in range(i, -1, -1):
                        if hasattr(msgs[j], "content") and "你是专业的旅行规划" in str(msgs[j].content or ""):
                            cutoff = j  # 从 planner SystemMessage 开始截断
                            break
                    break

            if cutoff < len(msgs):
                cleaned = msgs[:cutoff]
                self.app.update_state(config, {"messages": cleaned})  # type: ignore[attr-defined]
                removed = len(msgs) - len(cleaned)
                print(f"   成功从被废弃的运行中清洗了 6 条规划师产生的碎片消息")

        return True, None

    async def plan_trip_stream(
        self,
        request: TripRequest,
        user_id: str = "",
        session_id: str = "",
        long_term_memory: str = "",
    ):
        """异步流式旅行规划 —— 使用 astream_events v2 实现 SSE 流式输出

        Yield 格式 (SSE):
          data: {"type": "status", "message": "..."}
          data: {"type": "chunk", "content": "..."}
          data: {"type": "complete", "data": {...}}
          data: {"type": "error", "message": "..."}

        Robustness:
          - asyncio.CancelledError 捕获: 客户端断开时立即取消底层 LLM 流
          - on_tool_end / on_tool_error: 工具完成/失败时通知前端
          - 心跳: 空闲超过 15s 时发送保活注释, 防止代理超时断开
        """
        import json as json_lib
        import asyncio as _asyncio

        NODE_STATUS_MAP = {
            "attractions": "🔍 正在搜索热门景点...",
            "weather": "🌤️ 正在查询天气...",
            "hotels": "🏨 正在搜索酒店...",
            "planner": "📋 正在生成行程计划...",
        }

        TOOL_STATUS_MAP = {
            "search_attractions": "正在调用高德地图搜索景点...",
            "search_hotels": "正在调用德地图搜索酒店...",
            "get_weather": "正在调用高德地图查询天气...",
        }

        try:
            thread_id = session_id or "default"
            print(f"\n{'='*60}")
            print(f"[Stream] Starting async streaming trip planning...")
            print(f"   City: {request.city} | User: {user_id} | Session: {thread_id}")

            # 会话注册 + 活跃标记
            self._register_session(thread_id)
            self._active_threads.add(thread_id)

            # 恢复上一轮计划摘要
            previous_plan_summary = ""
            if session_id:
                try:
                    config = {"configurable": {"thread_id": session_id}}
                    last_checkpoint = self.app.get_state(config)  # type: ignore[attr-defined]
                    if last_checkpoint and last_checkpoint.values:
                        prev_plan = last_checkpoint.values.get("final_plan")
                        if prev_plan:
                            previous_plan_summary = _summarize_plan(prev_plan)
                except Exception:
                    pass

            initial_state: TripGraphState = {
                "messages": [],
                "request": request,
                "long_term_memory": long_term_memory,
                "previous_plan_summary": previous_plan_summary,
                "attractions": "",
                "weather": "",
                "hotels": "",
                "final_plan": None,
            }

            run_config = {"configurable": {"thread_id": session_id or "default"}}

            current_node = None
            final_plan_data = None
            planner_chunks: list = []
            planner_reached = False  # 追踪是否进入了 planner 节点 (用于检测中断)
            collected_summary = ""   # 中断时向前端展示已收集的数据摘要

            # 心跳计时器
            HEARTBEAT_INTERVAL = 15.0
            last_yield_time = time.monotonic()

            async for event in self.app.astream_events(initial_state, run_config, version="v2"):
                event_type = event.get("event", "")
                event_name = event.get("name", "")

                # --- 心跳: 长时间无事件时发送保活注释, 防代理/浏览器超时 ---
                now = time.monotonic()
                if now - last_yield_time > HEARTBEAT_INTERVAL:
                    yield ": heartbeat\n\n"
                    print(f" [stream] 已发送心跳（空闲 {now - last_yield_time:.0f}s）")
                last_yield_time = now

                # --- 节点启动事件 ---标准的官方特征码on_chain_start
                if event_type == "on_chain_start" and event_name in NODE_STATUS_MAP:
                    current_node = event_name
                    if event_name == "planner":
                        planner_reached = True#可以作为后续逻辑（比如判断整个流是否是因为人工拦截而中止、还是因为中途崩溃而夭折）的一个决定性判定依据
                    msg = NODE_STATUS_MAP[event_name]
                    print(f"   [Stream] 节点启动: {event_name}")
                    yield f"data: {json_lib.dumps({'type': 'status', 'node': event_name, 'message': msg}, ensure_ascii=False)}\n\n"

                # --- 工具调用开始 ---
                elif event_type == "on_tool_start" and event_name in TOOL_STATUS_MAP:
                    tool_input = event.get("data", {}).get("input", {})
                    args_str = ", ".join(f"{k}={v}" for k, v in tool_input.items() if k != "type")
                    msg = f"⚙️ {TOOL_STATUS_MAP[event_name]} ({args_str})"
                    print(f"   [Stream] Tool start: {event_name}({args_str})")
                    yield f"data: {json_lib.dumps({'type': 'status', 'node': current_node, 'message': msg}, ensure_ascii=False)}\n\n"

                # --- 工具调用完成 (成功) ---
                elif event_type == "on_tool_end" and event_name in TOOL_STATUS_MAP:
                    print(f"   [Stream] Tool end: {event_name}")
                    yield f"data: {json_lib.dumps({'type': 'status', 'node': current_node, 'message': f'✅ 工具 {event_name} 执行完成'}, ensure_ascii=False)}\n\n"

                # --- 工具调用异常 ---
                elif event_type == "on_tool_error":
                    error_info = event.get("data", {}).get("error", str(event))
                    tool_name = event_name or "unknown"
                    print(f"   [Stream] Tool error: {tool_name}: {error_info}")
                    yield f"data: {json_lib.dumps({'type': 'status', 'node': current_node, 'message': f'⚠️ 工具 {tool_name} 异常: {str(error_info)[:120]}'}, ensure_ascii=False)}\n\n"

                # --- LLM Token 流式输出 (仅限 Planner 节点) ---
                elif event_type == "on_chat_model_stream" and current_node == "planner":
                    chunk_data = event.get("data", {}).get("chunk", None)
                    if chunk_data and hasattr(chunk_data, "content") and chunk_data.content:
                        token = chunk_data.content
                        planner_chunks.append(token)
                        yield f"data: {json_lib.dumps({'type': 'chunk', 'content': token}, ensure_ascii=False)}\n\n"

                # --- 节点完成事件 ---
                elif event_type == "on_chain_end" and event_name in NODE_STATUS_MAP:
                    output = event.get("data", {}).get("output", {})
                    if event_name == "planner" and isinstance(output, dict):
                        final_plan_data = output.get("final_plan")
                    # 检查节点输出中是否包含错误标记
                    for key in ("attractions", "weather", "hotels"):
                        if isinstance(output, dict) and key in output:
                            val = str(output.get(key, ""))
                            if val.startswith("[景点搜索失败]") or val.startswith("[天气查询失败]") or val.startswith("[酒店搜索失败]"):
                                yield f"data: {json_lib.dumps({'type': 'status', 'node': event_name, 'message': f'⚠️ {val[:150]}'}, ensure_ascii=False)}\n\n"
                    print(f"   [Stream] Node end: {event_name}")

            # --- 流结束: 判断是中断还是完成 ---
            if final_plan_data:
                # 正常路径: planner 执行完毕, 有 final_plan
                if hasattr(final_plan_data, "model_dump"):
                    plan_dict = final_plan_data.model_dump()
                elif hasattr(final_plan_data, "dict"):
                    plan_dict = final_plan_data.dict()
                else:
                    plan_dict = final_plan_data
                self._last_state = {"final_plan": final_plan_data, "request": request}
                yield f"data: {json_lib.dumps({'type': 'complete', 'data': plan_dict}, ensure_ascii=False)}\n\n"
                print(f"   [Stream] Complete! Plan generated")

            elif not planner_reached and current_node == "hotels":
                # Human-in-the-loop: 图在 planner 前被 interrupt_before 暂停
                # 读取当前 checkpoint 中的 attractions/weather/hotels 构建摘要
                try:
                    chk = self.app.get_state(run_config)  # type: ignore[attr-defined]
                    if chk and chk.values:
                        attrs = str(chk.values.get("attractions", ""))
                        wthr = str(chk.values.get("weather", ""))
                        htls = str(chk.values.get("hotels", ""))
                        collected_summary = (
                            f"已收集数据:\n"
                            f"- 景点: {attrs[:200]}...\n" if len(attrs) > 200 else f"- 景点: {attrs}\n"
                            f"- 天气: {wthr[:100]}...\n" if len(wthr) > 100 else f"- 天气: {wthr}\n"
                            f"- 酒店: {htls[:150]}...\n" if len(htls) > 150 else f"- 酒店: {htls}\n"
                        )
                except Exception:
                    collected_summary = "已为您搜索到景点、天气和酒店信息。"

                interrupt_msg = (
                    f"📋 基础数据已准备完毕!\n\n"
                    f"{collected_summary}\n"
                    f"是否需要现在生成最终旅行计划? 您也可以输入修改意见 (如: '多安排一些博物馆', '酒店换成全季')。"
                )
                print(f"   [Stream] Interrupted before planner (Human-in-the-loop)")
                yield f"data: {json_lib.dumps({'type': 'interrupt', 'message': interrupt_msg, 'node': 'planner'}, ensure_ascii=False)}\n\n"

            else:
                # 降级: graph 异常终止 (非中断, 非成功)
                yield f"data: {json_lib.dumps({'type': 'status', 'message': '⚠��� 流式解析降级, 使用同步��底...'}, ensure_ascii=False)}\n\n"
                fallback_plan = _create_fallback_plan(request)
                plan_dict = fallback_plan.model_dump()
                yield f"data: {json_lib.dumps({'type': 'complete', 'data': plan_dict}, ensure_ascii=False)}\n\n"

        except _asyncio.CancelledError:
            print(f"   [Stream] Client disconnected (CancelledError) — cleaning up")
            raise

        except GeneratorExit:
            print(f"   [Stream] GeneratorExit — client disconnected")

        except Exception as e:
            import traceback
            print(f"   [Stream ERR] {type(e).__name__}: {e}")
            traceback.print_exc()
            error_msg = f"流式生成失败: {type(e).__name__}: {str(e)}"
            yield f"data: {json_lib.dumps({'type': 'error', 'message': error_msg}, ensure_ascii=False)}\n\n"
            try:
                fallback = _create_fallback_plan(request)
                plan_dict = fallback.model_dump()
                yield f"data: {json_lib.dumps({'type': 'complete', 'data': plan_dict}, ensure_ascii=False)}\n\n"
            except Exception:
                pass

        finally:
            # 清理: 无论正常/异常/中断退出, 都释放 active 标记
            tid = session_id or "default"
            self._active_threads.discard(tid)
            self._register_session(tid)  # 更新时间戳, 用于 TTL 判断

    async def resume_trip_stream(
        self,
        session_id: str,
        user_feedback: str = "",
    ):
        """从 interrupt_before=["planner"] 断点恢复, 继续流式生成

        流程:
          1. 通过 thread_id 从 checkpointer 恢复暂停的状态
          2. 将用户反馈注入 messages
          3. 用 app.astream_events(None, config) 恢复执行 (None = 从断点续跑)
          4. 只流式输出 planner 节点的 token (因为前三个节点已完成)

        Args:
          session_id: 与��始请求相同的 session_id → thread_id
          user_feedback: 用户输入的意见 (如 "多安排博物馆", "酒店换成全季")
                         空字符串表示直接确认, 不修改
        """
        import json as json_lib
        import asyncio as _asyncio

        try:
            config = {"configurable": {"thread_id": session_id}}
            print(f"\n[Resume] Resuming from interrupt for session={session_id}")
            print(f"   User feedback: '{user_feedback[:200]}'")

            # Step 0: 状态校验 + 防并发 + 脏消息清理
            is_valid, err_msg = self._validate_and_clean_resume_state(config)
            if not is_valid:
                print(f"   [Resume] Validation failed: {err_msg}")
                yield f"data: {json_lib.dumps({'type': 'error', 'message': err_msg}, ensure_ascii=False)}\n\n"
                return

            # 标记为活跃线程
            self._active_threads.add(session_id)

            # Step 1: 获取暂停时的状态 (已在 _validate_and_clean_resume_state 中校验过)
            last_state = self.app.get_state(config)  # type: ignore[attr-defined]
            saved = last_state.values
            request = saved.get("request")

            if user_feedback.strip():
                # 将用户反注入 messages → Planner 节点能看到
                from langchain_core.messages import HumanMessage as HM
                self.app.update_state(
                    config,
                    {"messages": [HM(content=f"[用户对基础数据的反馈] {user_feedback.strip()}")]},
                )  # type: ignore[attr-defined]
                print(f"   [Resume] User feedback injected into state")

            # Step 2: 用 None 作为输入恢复执行 (LangGraph 从断点继续)
            yield f"data: {json_lib.dumps({'type': 'status', 'message': '📋 正在根据您的反馈生成最终计划...'}, ensure_ascii=False)}\n\n"

            planner_output = []
            final_plan_data = None
            # 注意这里的第一个参数是 None！这是 LangGraph 的终极契约：
            # 传入 None 意味着：“不要从头开始，就从你上次断气的地方（planner节点前）接着跑！”

            async for event in self.app.astream_events(None, config, version="v2"):
                event_type = event.get("event", "")
                event_name = event.get("name", "")

                # Token 流式输出 (planner 节点的 LLM)
                if event_type == "on_chat_model_stream":
                    chunk_data = event.get("data", {}).get("chunk", None)
                    if chunk_data and hasattr(chunk_data, "content") and chunk_data.content:
                        token = chunk_data.content
                        planner_output.append(token)
                        yield f"data: {json_lib.dumps({'type': 'chunk', 'content': token}, ensure_ascii=False)}\n\n"

                # planner 节点完成 → 提取 final_plan
                elif event_type == "on_chain_end" and event_name == "planner":
                    output = event.get("data", {}).get("output", {})
                    if isinstance(output, dict):
                        final_plan_data = output.get("final_plan")
                    print(f"   [Resume] Planner node completed")

            # Step 3: Yield 完整计划
            if final_plan_data:
                if hasattr(final_plan_data, "model_dump"):
                    plan_dict = final_plan_data.model_dump()
                elif hasattr(final_plan_data, "dict"):
                    plan_dict = final_plan_data.dict()
                else:
                    plan_dict = final_plan_data
                if request:
                    self._last_state = {"final_plan": final_plan_data, "request": request}
                yield f"data: {json_lib.dumps({'type': 'complete', 'data': plan_dict}, ensure_ascii=False)}\n\n"
                print(f"   [Resume] Complete! Plan generated with user feedback")
            else:
                # 降级
                if request:
                    fallback = _create_fallback_plan(request)
                else:
                    from ..models.schemas import TripRequest
                    fallback = _create_fallback_plan(TripRequest(
                        city="未知", start_date="2025-01-01", end_date="2025-01-01",
                        travel_days=1, transportation="", accommodation=""
                    ))
                plan_dict = fallback.model_dump()
                yield f"data: {json_lib.dumps({'type': 'complete', 'data': plan_dict}, ensure_ascii=False)}\n\n"

        except _asyncio.CancelledError:
            print(f"   [Resume] Client disconnected (CancelledError)")
            raise

        except GeneratorExit:
            print(f"   [Resume] GeneratorExit — client disconnected")

        except Exception as e:
            import traceback
            print(f"   [Resume ERR] {type(e).__name__}: {e}")
            traceback.print_exc()
            yield f"data: {json_lib.dumps({'type': 'error', 'message': f'恢复失败: {type(e).__name__}: {str(e)}'}, ensure_ascii=False)}\n\n"

        finally:
            self._active_threads.discard(session_id)
            self._register_session(session_id)

    def get_conversation_summary(self) -> str:
        """从最后一次执行的状态中建对话摘要 (供 RAG 提取长期偏好使用)"""
        if self._last_state is None:
            return ""

        state = self._last_state
        parts = []

        request = state.get("request")
        if request:
            parts.append(f"目的地: {request.city}")
            parts.append(f"日期: {request.start_date} ~ {request.end_date}, {request.travel_days}天")
            parts.append(f"交通: {request.transportation}, 住宿: {request.accommodation}")
            if request.preferences:
                parts.append(f"偏好: {', '.join(request.preferences)}")
            if request.free_text_input:
                parts.append(f"用户额外要求: {request.free_text_input}")

        messages = state.get("messages", [])
        if messages:
            parts.append("--- 对话记录 ---")
            for msg in messages:
                if hasattr(msg, "content"):
                    role = type(msg).__name__.replace("Message", "")
                    content = msg.content[:300]  # 截断长消息
                    parts.append(f"[{role}] {content}")

        return "\n".join(parts)


_multi_agent_planner: Optional[MultiAgentTripPlanner] = None


def get_trip_planner_agent() -> MultiAgentTripPlanner:
    global _multi_agent_planner
    if _multi_agent_planner is None:
        _multi_agent_planner = MultiAgentTripPlanner()
    return _multi_agent_planner

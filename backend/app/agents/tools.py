"""LangChain @tool 定义 —— 将高德地图服务封装为原生 Function Calling 工具

每个工具:
  1. 使用 pydantic.BaseModel + Field 严格定义参数 schema
  2. 使用 @tool(args_schema=...) 装饰器绑定参数类型
  3. 内置 try-except, 失败时返回字符串错误信息, 绝不抛出异常
"""

from pydantic import BaseModel, Field
from langchain_core.tools import tool

from ..services.amap_service import get_amap_service


# ==================== 坐标辅助函数 ====================

def _format_coord(location_str: str) -> str:
    """将高德 'lng,lat' 字符串解析为 "经度: X | 纬度: Y" 格式,
    降低 LLM 手动拆分逗号分隔字符串的出错概率。"""
    if not location_str or ',' not in location_str:
        return "坐标: (无效)"
    try:
        parts = location_str.split(',')
        lng = float(parts[0].strip())
        lat = float(parts[1].strip())
        return f"经度: {lng} | 纬度: {lat}"
    except (ValueError, IndexError):
        return f"坐标: {location_str} (格式异常)"


# ==================== 参数 Schema 定义 ====================

class AmapSearchSchema(BaseModel):
    """高德地图 POI 搜索参数"""
    keywords: str = Field(
        ...,
        description="搜索关键词, 例如 '故宫'、'博物馆'、'经济型酒店'。支持多个关键词用 | 分隔, 例如 '景点|公园'",
        examples=["故宫|天坛|颐和园"],
    )
    city: str = Field(
        ...,
        description="目标城市名称, 例如 '北京'、'上海'、'杭州'",
        examples=["北京"],
    )
    citylimit: bool = Field(
        default=True,
        description="是否将搜索范围严格限制在指定城市内。默认 True, 只在目标城市内搜索",
    )
    offset: int = Field(
        default=10,
        ge=1,
        le=25,
        description="返回 POI 数量上限, 范围 1-25, 默认 10",
    )


class AmapWeatherSchema(BaseModel):
    """高德地图天气查询参数"""
    city: str = Field(
        ...,
        description="目标城市名称, 例如 '北京'、'上海'。必须是中文城市名",
        examples=["北京"],
    )


# ==================== LangChain Tool 定义 ====================

@tool(args_schema=AmapSearchSchema)
def search_attractions(keywords: str, city: str, citylimit: bool = True, offset: int = 10) -> str:
    """搜索城市内的景点 POI 信息。

    根据关键词和城市名, 调用高德地图 POI 搜索接口,
    返回景点名称、地址、经纬度坐标、类别、评分等真实数据。
    适用于搜索旅游景点、公园、博物馆、历史遗迹等。
    """
    try:
        amap = get_amap_service()
        pois = amap.text_search(keywords=keywords, city=city, citylimit=citylimit, offset=offset)
        if not pois:
            return f"[搜索结果] 未在 {city} 中找到与 '{keywords}' 相关的景点。请尝试更换关键词后重新搜索。"

        lines = [f"=== {city} 景点搜索结果 ({len(pois)}条) ==="]
        for i, poi in enumerate(pois, 1):
            name = poi.get("name", "未知")
            address = poi.get("address", "未知")
            location = poi.get("location", "")
            biz_type = poi.get("type", "")
            biz_ext = poi.get("biz_ext", {})
            rating = biz_ext.get("rating", "N/A") if isinstance(biz_ext, dict) else "N/A"
            coord_text = _format_coord(location)
            lines.append(f"{i}. {name}")
            lines.append(f"   地址: {address} | {coord_text} | 类型: {biz_type} | 评分: {rating}")
        return "\n".join(lines)

    except Exception as e:
        return f"[工具错误] 景点搜索失败: {type(e).__name__}: {str(e)}。请稍后重试或调整搜索参数。"


@tool(args_schema=AmapSearchSchema)
def search_hotels(keywords: str, city: str, citylimit: bool = True, offset: int = 10) -> str:
    """搜索城市内的酒店/住宿 POI 信息。

    根据住宿偏好关键词和城市名, 调用高德地图 POI 搜索接口,
    返回酒店名称、地址、经纬度坐标、评分等真实数据。
    适用于搜索经济型酒店、豪华酒店、民宿、青旅等住宿场所。
    """
    try:
        amap = get_amap_service()
        pois = amap.text_search(keywords=keywords, city=city, citylimit=citylimit, offset=offset)
        if not pois:
            return f"[搜索结果] 未在 {city} 中找到与 '{keywords}' 相关的酒店。请尝试更换关键词后重新搜索。"

        lines = [f"=== {city} 酒店搜索结果 ({len(pois)}条) ==="]
        for i, poi in enumerate(pois, 1):
            name = poi.get("name", "未知")
            address = poi.get("address", "未知")
            location = poi.get("location", "")
            biz_ext = poi.get("biz_ext", {})
            rating = biz_ext.get("rating", "N/A") if isinstance(biz_ext, dict) else "N/A"
            coord_text = _format_coord(location)
            lines.append(f"{i}. {name}")
            lines.append(f"   地址: {address} | {coord_text} | 评分: {rating}")
        return "\n".join(lines)

    except Exception as e:
        return f"[工具错误] 酒店搜索失败: {type(e).__name__}: {str(e)}。请稍后重试或调整搜索参数。"


@tool(args_schema=AmapWeatherSchema)
def get_weather(city: str) -> str:
    """查询指定城市未来几天的天气预报。

    调用高德地图天气查询接口, 返回未来数天的白天/夜间天气状况、
    温度、风向、风力等真实气象数据。
    """
    try:
        amap = get_amap_service()
        forecasts = amap.search_weather(city=city)
        if not forecasts:
            return f"[天气查询] 未获取到 {city} 的天气数据。请确认城市名称正确后重试。"

        lines = [f"=== {city} 天气预报 ==="]
        for forecast in forecasts[:1]:
            casts = forecast.get("casts", [])[:7]
            if not casts:
                lines.append("(暂无详细的逐日预报数据)")
                continue
            for cast in casts:
                date_str = cast.get("date", "?")
                day_weather = cast.get("dayweather", "?")
                day_temp = cast.get("daytemp", "?")
                night_weather = cast.get("nightweather", "?")
                night_temp = cast.get("nighttemp", "?")
                wind = cast.get("daywind", cast.get("daywind", ""))
                wind_power = cast.get("daypower", "")
                wind_str = f" | 风向: {wind} {wind_power}级" if wind else ""
                lines.append(
                    f"  {date_str}: 白天 {day_weather} {day_temp}°C / "
                    f"夜间 {night_weather} {night_temp}°C{wind_str}"
                )
        return "\n".join(lines)

    except Exception as e:
        return f"[工具错误] 天气查询失败: {type(e).__name__}: {str(e)}。请稍后重试。"


# ==================== 工具汇总 ====================

AGENT_TOOLS = [search_attractions, search_hotels, get_weather]

# 按功能分类的工具组, 方便不同 Agent 按需绑定
ATTRACTION_TOOLS = [search_attractions]
HOTEL_TOOLS = [search_hotels]
WEATHER_TOOLS = [get_weather]

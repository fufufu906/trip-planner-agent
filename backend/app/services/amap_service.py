
import json
import time
import warnings
from typing import List, Dict, Any, Optional

import httpx

from ..config import get_settings
from ..models.schemas import Location


class AmapService:
    """通过连接池和重试机制，使用直接 HTTP 调用提供 Amap API 服务"""

    BASE_URL = "https://restapi.amap.com/v3"
    MAX_RETRIES = 3
    RETRY_DELAY = 2.0

    def __init__(self):
        settings = get_settings()
        self.api_key = settings.amap_api_key
        if not self.api_key:
            print("[WARN] Amap API Key not configured")

        # 用来屏蔽（隐藏）控制台里关于“未验证的 HTTPS 请求”的烦人警告信息。
        warnings.filterwarnings("ignore", message=".*Unverified HTTPS.*")
        self._client = httpx.Client(
            timeout=30.0,
            verify=False,
            limits=httpx.Limits(max_keepalive_connections=5, max_connections=10),
        )

    def _get(self, endpoint: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """带有重试逻辑的 GET 请求"""
        #自动注入凭证与拼接 URL
        params["key"] = self.api_key
        url = f"{self.BASE_URL}/{endpoint}"

        last_error = None
        for attempt in range(self.MAX_RETRIES + 1):
            try:
                response = self._client.get(url, params=params)
                response.raise_for_status()
                return response.json()
            except Exception as e:
                last_error = e
                if attempt < self.MAX_RETRIES:
                    time.sleep(self.RETRY_DELAY * (attempt + 1))
                    continue

        print(f"[ERR] Amap API failed [{endpoint}] after {self.MAX_RETRIES+1} attempts: {last_error}")
        return {"status": "0", "info": str(last_error)}

    #：组装高德参数、发送请求并解析、异常警告与容错兜底
    def text_search(
        self, keywords: str, city: str,
        citylimit: bool = True, offset: int = 20, page: int = 1
    ) -> List[Dict[str, Any]]:
        params = {
            "keywords": keywords, "city": city,
            "citylimit": str(citylimit).lower(),
            "offset": offset, "page": page, "extensions": "all"
        }
        result = self._get("place/text", params)
        if result.get("status") == "1":
            return result.get("pois", [])
        print(f"[WARN] Text search failed: {result.get('info', 'unknown')}")
        return []

    def search_weather(self, city: str, extensions: str = "all") -> List[Dict[str, Any]]:
        params = {"city": city, "extensions": extensions}
        result = self._get("weather/weatherInfo", params)
        if result.get("status") == "1":
            return result.get("forecasts", [])
        print(f"[WARN] Weather query failed: {result.get('info', 'unknown')}")
        return []

    def get_poi_detail(self, poi_id: str) -> Dict[str, Any]:
        params = {"id": poi_id}
        result = self._get("place/detail", params)
        if result.get("status") == "1":
            pois = result.get("pois", [])
            return pois[0] if pois else {}
        return {}

    #“把文字地址翻译成经纬度坐标”
    def geocode(self, address: str, city: Optional[str] = None) -> Optional[Location]:
        params = {"address": address}
        if city:
            params["city"] = city
        result = self._get("geocode/geo", params)
        if result.get("status") == "1":
            geocodes = result.get("geocodes", [])
            if geocodes:
                location_str = geocodes[0].get("location", "")# 获取最匹配的第一条结果
                if "," in location_str:
                    lng, lat = location_str.split(",")
                    return Location(longitude=float(lng), latitude=float(lat))
        return None

    def plan_route(
            self, origin_address: str, destination_address: str,
            origin_city: Optional[str] = None,
            destination_city: Optional[str] = None,
            route_type: str = "walking"
    ) -> Dict[str, Any]:
        """带有自动地理编码转换的高德路径规划"""

        # 1. 自动校准：如果传入的是文本地址，自动调用本地的 geocode 翻译成经纬度
        origin_geo = self.geocode(origin_address, origin_city)
        dest_geo = self.geocode(destination_address, destination_city)

        if not origin_geo or not dest_geo:
            return {"status": "0", "info": "起点或终点地址解析经纬度失败"}

        endpoint_map = {
            "walking": "direction/walking",
            "driving": "direction/driving",
            "transit": "direction/transit/integrated"
        }
        endpoint = endpoint_map.get(route_type, "direction/walking")

        # 高德官方要求格式：经度,纬度 (float 转作 string)
        params: Dict[str, Any] = {
            "origin": f"{origin_geo.longitude},{origin_geo.latitude}",
            "destination": f"{dest_geo.longitude},{dest_geo.latitude}"
        }

        # 2. 修复 Bug：只有公交（transit）才需要配置城市参数
        if route_type == "transit":
            if origin_city:
                params["city"] = origin_city
            if destination_city:
                params["cityd"] = destination_city

        result = self._get(endpoint, params)
        if result.get("status") == "1":
            return result.get("route", result)
        return {"raw": json.dumps(result, ensure_ascii=False)}
    def close(self):
        self._client.close()


_amap_service: Optional[AmapService] = None


def get_amap_service() -> AmapService:
    global _amap_service
    if _amap_service is None:
        _amap_service = AmapService()
        print("[OK] Amap service initialized")
    return _amap_service

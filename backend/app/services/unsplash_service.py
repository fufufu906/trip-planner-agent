"""Unsplash图片服务"""

import requests
import time
import random
from typing import List, Optional
from ..config import get_settings

class UnsplashService:
    """Unsplash图片服务类"""

    def __init__(self):
        """初始化服务"""
        settings = get_settings()
        self.access_key = settings.unsplash_access_key
        self.base_url = "https://api.unsplash.com"
        # 简单缓存: name → photo_url，同一景点返回同一张图
        self._photo_cache: dict = {}

    def search_photos(self, query: str, per_page: int = 5, page: int = 1, order_by: str = "relevant") -> List[dict]:
        """
        搜索图片

        Args:
            query: 搜索关键词
            per_page: 每页数量
            page: 页码
            order_by: 排序方式 (relevant/latest)

        Returns:
            图片列表
        """
        try:
            url = f"{self.base_url}/search/photos"
            params = {
                "query": query,
                "per_page": per_page,
                "page": page,
                "order_by": order_by,
                "client_id": self.access_key
            }

            max_retries = 2
            timeout_seconds = 20
            for attempt in range(max_retries + 1):
                try:
                    response = requests.get(url, params=params, timeout=timeout_seconds)
                    response.raise_for_status()
                    data = response.json()
                    results = data.get("results", [])

                    # 提取图片URL
                    photos = []
                    for photo in results:
                        photos.append({
                            "id": photo.get("id"),
                            "url": photo.get("urls", {}).get("regular"),
                            "thumb": photo.get("urls", {}).get("thumb"),
                            "description": photo.get("description") or photo.get("alt_description"),
                            "photographer": photo.get("user", {}).get("name")
                        })

                    return photos
                except requests.RequestException as err:
                    if attempt < max_retries:
                        time.sleep(1.5 * (attempt + 1))
                        continue
                    raise

        except Exception as e:
            print(f"[ERR] Unsplash搜索失败: {str(e)}")
            return []

    def get_photo_url(self, query: str, cache_key: str = None) -> Optional[str]:
        """
        获取单张图片URL（带缓存 + 随机选取，避免同一城市景点全用同一张图）

        Args:
            query: 搜索关键词
            cache_key: 缓存键（如有则优先返回缓存中的URL）

        Returns:
            图片URL
        """
        # 有缓存直接返回
        if cache_key and cache_key in self._photo_cache:
            return self._photo_cache[cache_key]

        # 随机参数组合：page∈[1,3], order_by∈[relevant,latest]
        # 这确保即使同一城市的相似查询也能拿到不同图片
        page = random.randint(1, 3)
        order_by = random.choice(["relevant", "latest"])
        photos = self.search_photos(query, per_page=5, page=page, order_by=order_by)
        if not photos:
            return None

        # 随机选取
        chosen = random.choice(photos)
        url = chosen.get("url")

        # 缓存
        if cache_key and url:
            self._photo_cache[cache_key] = url

        return url

    def get_cached_url(self, key: str) -> Optional[str]:
        """读取缓存"""
        return self._photo_cache.get(key)

    def set_cached_url(self, key: str, url: str):
        """写入缓存"""
        self._photo_cache[key] = url


# 全局服务实例
_unsplash_service = None


def get_unsplash_service() -> UnsplashService:
    """获取Unsplash服务实例(单例模式)"""
    global _unsplash_service

    if _unsplash_service is None:
        _unsplash_service = UnsplashService()

    return _unsplash_service

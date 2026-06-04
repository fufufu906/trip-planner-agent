"""POI API routes"""

from fastapi import APIRouter, HTTPException, Response
import requests
from pydantic import BaseModel
from typing import Optional
from urllib.parse import quote
from ...services.amap_service import get_amap_service
from ...services.unsplash_service import get_unsplash_service

router = APIRouter(prefix="/poi", tags=["POI"])


class POIDetailResponse(BaseModel):
    success: bool
    message: str
    data: Optional[dict] = None


@router.get("/detail/{poi_id}", response_model=POIDetailResponse, summary="Get POI detail")
async def get_poi_detail(poi_id: str):
    try:
        amap_service = get_amap_service()
        result = amap_service.get_poi_detail(poi_id)
        return POIDetailResponse(success=True, message="POI detail retrieved", data=result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"POI detail failed: {str(e)}")


@router.get("/search", summary="Search POI")
async def search_poi(keywords: str, city: str = "Beijing"):
    try:
        amap_service = get_amap_service()
        result = amap_service.text_search(keywords, city)
        return {"success": True, "message": "Search succeeded", "data": result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Search failed: {str(e)}")


@router.get("/photo", summary="Get attraction photo")
async def get_attraction_photo(name: str, city: Optional[str] = None):
    try:
        unsplash_service = get_unsplash_service()
        cache_key = f"{name}:{city}" if city else name

        # 先查缓存，避免同一景点重复请求且保证前后端图片一致
        cached = unsplash_service.get_cached_url(cache_key)
        if cached:
            return {
                "success": True, "message": "Photo retrieved (cached)",
                "data": {"name": name, "photo_url": cached,
                         "proxy_url": f"/api/poi/photo/image?name={quote(name)}&city={quote(city or '')}"}
            }

        query_candidates = []
        if city:
            query_candidates.extend([
                f"{name} {city} attraction", f"{name} {city} landmark",
                f"{city} {name}", f"{name} {city}"
            ])
        query_candidates.extend([f"{name} scenic spot", f"{name} landmark", name])

        photo_url = None
        for query in query_candidates:
            photo_url = unsplash_service.get_photo_url(query, cache_key=cache_key)
            if photo_url:
                break

        if photo_url:
            return {
                "success": True, "message": "Photo retrieved",
                "data": {"name": name, "photo_url": photo_url,
                         "proxy_url": f"/api/poi/photo/image?name={quote(name)}&city={quote(city or '')}"}
            }
        return {"success": False, "message": "No photo found", "data": None}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Photo retrieval failed: {str(e)}")


@router.get("/photo/image", summary="Get attraction photo image (uses cache)")
async def get_attraction_photo_image(name: str, city: Optional[str] = None):
    try:
        unsplash_service = get_unsplash_service()
        cache_key = f"{name}:{city}" if city else name

        # 从缓存获取（与 /photo 接口保持一致，不重复查询 Unsplash）
        photo_url = unsplash_service.get_cached_url(cache_key)
        if not photo_url:
            # 缓存未命中则查询并缓存
            query_candidates = []
            if city:
                query_candidates.extend([
                    f"{name} {city} attraction", f"{name} {city} landmark",
                    f"{city} {name}", f"{name} {city}"
                ])
            query_candidates.extend([f"{name} scenic spot", f"{name} landmark", name])
            for query in query_candidates:
                photo_url = unsplash_service.get_photo_url(query, cache_key=cache_key)
                if photo_url:
                    break

        if not photo_url:
            raise HTTPException(status_code=404, detail="Photo not found")

        resp = requests.get(photo_url, timeout=20)
        resp.raise_for_status()
        content_type = resp.headers.get("content-type", "image/jpeg")
        return Response(content=resp.content, media_type=content_type)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Photo image retrieval failed: {str(e)}")

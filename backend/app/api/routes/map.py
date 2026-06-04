"""Map service API routes"""

from fastapi import APIRouter, HTTPException, Query
from ...models.schemas import (
    POIInfo, POISearchResponse, RouteInfo, RouteRequest, RouteResponse, WeatherInfo, WeatherResponse
)
from ...services.amap_service import get_amap_service

router = APIRouter(prefix="/map", tags=["Map Service"])


@router.get("/poi", response_model=POISearchResponse, summary="Search POI")
async def search_poi(
    keywords: str = Query(..., description="Search keywords"),
    city: str = Query(..., description="City"),
    citylimit: bool = Query(True, description="Limit to city")
):
    try:
        service = get_amap_service()
        pois = service.text_search(keywords, city, citylimit)
        poi_items = [POIInfo(**poi) if isinstance(poi, dict) else poi for poi in pois]
        return POISearchResponse(success=True, message="POI search succeeded", data=poi_items)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"POI search failed: {str(e)}")


@router.get("/weather", response_model=WeatherResponse, summary="Query weather")
async def get_weather(city: str = Query(..., description="City name")):
    try:
        service = get_amap_service()
        weather_info = service.search_weather(city)
        weather_items = [WeatherInfo(**item) if isinstance(item, dict) else item for item in weather_info]
        return WeatherResponse(success=True, message="Weather query succeeded", data=weather_items)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Weather query failed: {str(e)}")


@router.post("/route", response_model=RouteResponse, summary="Plan route")
async def plan_route(request: RouteRequest):
    try:
        service = get_amap_service()
        route_info = service.plan_route(
            origin_address=request.origin_address,
            destination_address=request.destination_address,
            origin_city=request.origin_city,
            destination_city=request.destination_city,
            route_type=request.route_type
        )
        route_item = RouteInfo(**route_info) if isinstance(route_info, dict) else route_info
        return RouteResponse(success=True, message="Route planning succeeded", data=route_item)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Route planning failed: {str(e)}")


@router.get("/health", summary="Health check")
async def health_check():
    try:
        service = get_amap_service()
        return {
            "status": "healthy",
            "service": "map-service",
            "api_key_configured": bool(service.api_key)
        }
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Service unavailable: {str(e)}")

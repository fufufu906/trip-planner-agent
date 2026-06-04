"""Trip planning API routes —— 记忆系统集成 + SSE 流式输出

流程:
  1. 接收请求 (含 user_id, session_id)
  2. retrieve_preferences(user_id) → RAG 长期记忆
  3. 注入 long_term_memory → LangGraph 执行规划
  4. 返回 TripPlan → BackgroundTasks 异步提取并存储偏好

SSE 流式路由:
  POST /api/trip/plan_stream → text/event-stream 实时输出 Agent 思考过程
"""

import asyncio
import json
import time
from fastapi import APIRouter, HTTPException, BackgroundTasks
from fastapi.responses import StreamingResponse
from ...models.schemas import TripRequest, TripPlanResponse, ResumeRequest
from ...agents.trip_planner_agent import get_trip_planner_agent

router = APIRouter(prefix="/trip", tags=["Trip Planning"])


@router.post("/plan", response_model=TripPlanResponse, summary="生成 trip plan (with memory)")
async def plan_trip(
    request: TripRequest,
    background_tasks: BackgroundTasks,
):
    """生成旅行计划 (集成短期 + 长期记忆)

    - user_id  → 长期记忆 (RAG): 检索历史偏好 + 计划完成后异步提取新偏好
    - session_id → 短期记忆 (MemorySaver): 同一会话的多轮对话上下文保持
    """
    try:
        start_ts = time.time()
        print(f"\n{'='*60}")
        print(f"[Request] Trip plan request:")
        print(f"   City: {request.city}")
        print(f"   Dates: {request.start_date} - {request.end_date}")
        print(f"   Days: {request.travel_days}")
        print(f"   User: {request.user_id or '(anonymous)'}")
        print(f"   Session: {request.session_id or '(default)'}")
        print(f"{'='*60}\n")

        # Step 1: 检索长期记忆 (RAG)
        long_term_memory = ""
        if request.user_id:
            from ...services.memory_service import retrieve_preferences
            preferences = retrieve_preferences(request.user_id)
            if preferences:
                long_term_memory = "\n".join(f"- {p}" for p in preferences)
                print(f"   [Memory] Injected {len(preferences)} long-term preferences")

        # Step 2: 执行 LangGraph 规划 (含短期记忆 checkpointer)
        agent = get_trip_planner_agent()
        trip_plan = agent.plan_trip(
            request=request,
            user_id=request.user_id or "",
            session_id=request.session_id or "",
            long_term_memory=long_term_memory,
        )

        elapsed = time.time() - start_ts
        print(f"[OK] Trip plan generated (elapsed: {elapsed:.2f}s)\n")

        # Step 3: 异步提取并存储长期偏好 (不阻塞用户响应)
        if request.user_id:
            conversation_summary = agent.get_conversation_summary()
            if conversation_summary:
                background_tasks.add_task(
                    _extract_and_store_async,
                    user_id=request.user_id,
                    chat_history=conversation_summary,
                )
                print(f"   [Memory] Background task scheduled for preference extraction")

        return TripPlanResponse(
            success=True,
            message="Trip plan generated successfully",
            data=trip_plan
        )

    except Exception as e:
        print(f"[ERR] Trip plan failed: {str(e)}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Trip plan failed: {str(e)}")


def _extract_and_store_async(user_id: str, chat_history: str):
    """后台任务: 从对话历史中提取偏好并存入向量数据库"""
    try:
        print(f"   [Memory BgTask]提取用户偏好 '{user_id}'...")
        from ...services.memory_service import extract_and_store_preferences

        stored = extract_and_store_preferences(user_id, chat_history)
        if stored:
            print(f"   [Memory BgTask] Stored {len(stored)} preferences: {stored}")
        else:
            print(f"   [Memory BgTask] 未提取到新的偏好")
    except Exception as e:
        # 后台任务中的异常不应影响主流程, 仅记录日志
        print(f"   [Memory BgTask ERR] {type(e).__name__}: {e}")


@router.post("/plan_stream", summary="生成行程计划 (SSE streaming)")
async def plan_trip_stream(
    request: TripRequest,
):
    """流式生成旅行计划 —— SSE (Server-Sent Events) 实时输出 Agent 思考过程

    事件类型:
      {"type": "status", "node": "...", "message": "..."}   ← Agent 状态更新
      {"type": "chunk", "content": "..."}                    ← Planner 逐字输出
      {"type": "complete", "data": {...}}                    ← 完整 TripPlan JSON
      {"type": "error", "message": "..."}                    ← 错误

    前端使用 fetch + ReadableStream 或 EventSource 读取
    """
    async def event_generator():
        # 立即发送 SSE 初始注释, 穿透 Nginx/代理缓冲区
        yield ":ok\n\n"

        try:
            start_ts = time.time()
            print(f"\n{'='*60}")
            print(f"[SSE Request] Stream trip plan:")
            print(f"   City: {request.city} | User: {request.user_id or '(anon)'} | Session: {request.session_id or '(default)'}")

            # Step 1: 检索长期记忆
            long_term_memory = ""
            if request.user_id:
                from ...services.memory_service import retrieve_preferences
                preferences = await asyncio.to_thread(retrieve_preferences, request.user_id)
                if preferences:
                    long_term_memory = "\n".join(f"- {p}" for p in preferences)
                    print(f"   [Memory] Injected {len(preferences)} long-term preferences")

            # Step 2: 流式执行 Agent
            agent = get_trip_planner_agent()
            chunk_count = 0
            async for sse_data in agent.plan_trip_stream(
                request=request,
                user_id=request.user_id or "",
                session_id=request.session_id or "",
                long_term_memory=long_term_memory,
            ):
                chunk_count += 1
                yield sse_data

            elapsed = time.time() - start_ts
            print(f"[SSE OK] Stream completed ({chunk_count} events, {elapsed:.2f}s)")

            # Step 3: RAG 偏好提取 (在流结束后同步执行, 但包裹 try-except 防止阻塞清理)
            if request.user_id:
                try:
                    conversation_summary = agent.get_conversation_summary()
                    if conversation_summary:
                        from ...services.memory_service import extract_and_store_preferences
                        # 用 asyncio.to_thread 避免阻塞事件循环
                        await asyncio.to_thread(
                            extract_and_store_preferences, request.user_id, conversation_summary
                        )
                        print(f"   [Memory] Preferences extracted and stored")
                except Exception as mem_err:
                    print(f"   [Memory ERR] {type(mem_err).__name__}: {mem_err}")

        except asyncio.CancelledError:
            print(f"   [SSE] Client disconnected (CancelledError)")
            raise  # 必须 re-raise, 让 ASGI 正确清理

        except GeneratorExit:
            print(f"   [SSE] GeneratorExit — client disconnected")

        except Exception as e:
            import traceback
            print(f"[SSE ERR] {type(e).__name__}: {e}")
            traceback.print_exc()
            yield f"data: {json.dumps({'type': 'error', 'message': f'{type(e).__name__}: {str(e)}'}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",  # 禁用 Nginx 缓冲
            "Access-Control-Allow-Origin": "*",
        },
    )


@router.post("/resume_stream", summary="从人机交互中断 (SSE) 恢复")
async def resume_trip_stream(
    req: ResumeRequest,
):
    """从 interrupt_before 断点恢复, 继续流式生成旅行计划

    前端在收到 type=interrupt 事件后, 用户输入反馈/确认,
    然后调用此接口继续生成。

    Args:
      session_id: 与初始 /plan_stream 请求相同的 session_id
      feedback:   用户反馈文本 (空字符串 = 直接确认)
    """
    async def event_generator():
        try:
            yield ":ok\n\n"  # 冲刷代理缓冲
            print(f"\n[SSE Resume] session={req.session_id}, feedback='{req.feedback[:100]}'")

            agent = get_trip_planner_agent()
            async for sse_data in agent.resume_trip_stream(
                session_id=req.session_id,
                user_feedback=req.feedback,
            ):
                yield sse_data

            print(f"[SSE Resume] Complete")

        except asyncio.CancelledError:
            print(f"   [SSE Resume] Client disconnected")
            raise

        except Exception as e:
            import traceback
            print(f"[SSE Resume ERR] {type(e).__name__}: {e}")
            traceback.print_exc()
            yield f"data: {json.dumps({'type': 'error', 'message': f'{type(e).__name__}: {str(e)}'}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
            "Access-Control-Allow-Origin": "*",
        },
    )


@router.get("/health", summary="Health check")
async def health_check():
    try:
        agent = get_trip_planner_agent()
        from ...services.memory_service import get_memory_stats
        memory_stats = get_memory_stats()
        return {
            "status": "healthy",
            "service": "trip-planner",
            "framework": "LangGraph",
            "pipeline": "attractions → weather → hotels → planner",
            "short_term_memory": "MemorySaver (checkpointer)",
            "long_term_memory": memory_stats,
        }
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Service unavailable: {str(e)}")


@router.delete("/memory/{user_id}", summary="删除用户的长期记忆")
async def delete_user_memory(user_id: str):
    """删除指定用户的所有长期记忆 (GDPR / 用户重置)"""
    try:
        from ...services.memory_service import delete_user_preferences
        count = delete_user_preferences(user_id)
        return {
            "success": True,
            "message": f"Deleted {count} 用户偏好记录 '{user_id}'",
            "deleted_count": count,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Memory 删除失败: {str(e)}")

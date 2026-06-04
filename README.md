# 🧳 智能旅行规划助手

基于 **LangGraph** 多智能体协作框架构建的智能旅行规划助手，集成高德地图 API，支持个性化旅行计划生成、实时 SSE 流式输出和人机交互反馈。

## ✨ 功能特点

- 🤖 **LangGraph 多智能体流水线**：`景点搜索 → 天气查询 → 酒店搜索 → 计划生成`，四个 Agent 节点协作完成旅行规划
- 🗺️ **高德地图深度集成**：POI 搜索、天气预报、步行/驾车/公交路线规划
- 🧠 **双重记忆系统**：MemorySaver 短期记忆（多轮对话上下文）+ ChromaDB 长期记忆（RAG 用户偏好提取）
- ✋ **Human-in-the-Loop**：规划中途可暂停，用户反馈后继续生成，支持增量修改
- 📡 **SSE 流式输出**：Server-Sent Events 实时推送 Agent 思考过程和生成结果
- 🎨 **现代前端**：Vue 3 + TypeScript + Ant Design Vue + 高德地图 JSAPI
- 📸 **景点图片**：对接 Unsplash API，自动获取景点实拍照片并缓存
- 📄 **PDF 导出**：支持将旅行计划导出为 PDF 文件

## 🛠️ 技术栈

### 后端
- **框架**: FastAPI
- **Agent 框架**: LangGraph（多节点流水线 + 原生 Function Calling）
- **LLM**: 默认 Qwen-Plus（阿里云 DashScope），兼容 OpenAI API 的任何模型
- **向量数据库**: ChromaDB（长期记忆 RAG）
- **地图服务**: 高德地图 Web 服务 API
- **图片服务**: Unsplash API（景点照片）

### 前端
- **框架**: Vue 3 + TypeScript
- **构建工具**: Vite
- **UI 组件库**: Ant Design Vue
- **地图**: 高德地图 JavaScript API（`@amap/amap-jsapi-loader`）
- **HTTP 客户端**: Axios
- **PDF 导出**: html2canvas + jsPDF

## 📁 项目结构

```
├── backend/                    # 后端服务
│   ├── app/
│   │   ├── agents/             # LangGraph Agent 实现
│   │   │   ├── trip_planner_agent.py  # 多 Agent 流水线（景点→天气→酒店→规划）
│   │   │   └── tools.py               # @tool 工具定义（高德地图搜索封装）
│   │   ├── api/                # FastAPI 路由
│   │   │   ├── main.py                # 应用入口 + CORS 配置
│   │   │   └── routes/
│   │   │       ├── trip.py            # 旅行规划（含 SSE 流式 + 断点恢复）
│   │   │       ├── poi.py             # POI 详情 + 景点照片
│   │   │       └── map.py             # 地图服务（搜索/天气/路线）
│   │   ├── services/           # 服务层
│   │   │   ├── amap_service.py        # 高德地图 HTTP 封装（含重试/连接池）
│   │   │   ├── llm_service.py         # DirectChatOpenAI（绕过代理的直连 LLM）
│   │   │   ├── memory_service.py      # ChromaDB 长期记忆（偏好提取/存储/检索）
│   │   │   └── unsplash_service.py    # Unsplash 图片搜索 + 缓存
│   │   ├── models/
│   │   │   └── schemas.py             # Pydantic 数据模型（请求/响应/实体）
│   │   └── config.py                  # 配置管理（环境变量 + Pydantic Settings）
│   ├── requirements.txt
│   ├── promptfooconfig.yaml           # Promptfoo 评估配置
│   ├── .env.example
│   └── run.py                         # 启动脚本
├── frontend/                   # 前端应用
│   ├── src/
│   │   ├── views/              # 页面视图
│   │   ├── services/           # API 调用封装
│   │   ├── types/              # TypeScript 类型定义
│   │   ├── App.vue
│   │   └── main.ts
│   ├── index.html
│   ├── package.json
│   ├── vite.config.ts
│   └── tsconfig.json
├── package.json                # 根目录（Playwright 测试）
└── README.md
```

## 🚀 快速开始

### 前提条件

- Python 3.10+
- Node.js 18+
- 高德地图 API Key（[申请地址](https://lbs.amap.com/)）
- LLM API Key（阿里云 DashScope 或 OpenAI 兼容接口）

### 后端安装

```bash
cd backend

# 1. 创建虚拟环境
python -m venv venv
# Windows:
venv\Scripts\activate
# macOS/Linux:
source venv/bin/activate

# 2. 安装依赖
pip install -r requirements.txt

# 3. 配置环境变量
cp .env.example .env
# 编辑 .env，填入 API Key：
#   AMAP_API_KEY=你的高德Key
#   LLM_API_KEY=你的LLM Key
#   LLM_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
#   LLM_MODEL_ID=qwen-plus

# 4. 启动服务
python run.py
# 或:
uvicorn app.api.main:app --reload --host 0.0.0.0 --port 8000
```

访问 `http://localhost:8000/docs` 查看 API 文档。

### 前端安装

```bash
cd frontend

# 1. 安装依赖
npm install

# 2. 配置环境变量（可选）
cp .env.example .env
# 填入高德地图 Web 端 JS API Key

# 3. 启动开发服务器
npm run dev
```

访问 `http://localhost:5173`。

## 📡 API 端点

启动后端后访问 `http://localhost:8000/docs` 查看完整文档。

| Method | Path | 说明 |
|--------|------|------|
| `POST` | `/api/trip/plan` | 生成旅行计划（含长期记忆注入） |
| `POST` | `/api/trip/plan_stream` | SSE 流式生成旅行计划 |
| `POST` | `/api/trip/resume_stream` | 从人机交互断点恢复流式生成 |
| `GET` | `/api/trip/health` | 规划服务健康检查 |
| `DELETE` | `/api/trip/memory/{user_id}` | 删除用户长期记忆 |
| `GET` | `/api/map/poi` | 搜索 POI |
| `GET` | `/api/map/weather` | 查询天气 |
| `POST` | `/api/map/route` | 规划路线 |
| `GET` | `/api/poi/detail/{poi_id}` | POI 详情 |
| `GET` | `/api/poi/photo` | 获取景点照片 URL |
| `GET` | `/api/poi/photo/image` | 获取景点照片图片（含缓存） |

## 🔧 核心实现

### LangGraph 多 Agent 流水线

```
用户请求
  │
  ▼
attractions (LLM + search_attractions tool)
  │  高德 POI 搜索真实景点数据
  ▼
weather (LLM + get_weather tool)
  │  高德天气预报
  ▼
hotels (LLM + search_hotels tool)
  │  高德酒店搜索
  ▼
planner (LLM 合成)
  │  基于前三步的真实数据生成完整旅行计划
  │  ← Human-in-the-Loop 断点，支持用户反馈后继续
  ▼
最终旅行计划
```

### 记忆系统

| 类型 | 技术 | 用途 | 生命周期 |
|------|------|------|----------|
| **短期记忆** | LangGraph MemorySaver | 按 `session_id` 保持多轮对话上下文 | 单次会话 |
| **长期记忆** | ChromaDB + RAG | 按 `user_id` 提取并持久化用户偏好 | 跨会话持久 |

### LLM 模型配置

支持任何 OpenAI 兼容接口，通过环境变量配置：

\`\`\`env
LLM_API_KEY=your_key
LLM_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
LLM_MODEL_ID=qwen-plus
\`\`\`

常见模型配置示例：

| 模型 | LLM_BASE_URL | LLM_MODEL_ID |
|------|-------------|--------------|
| 通义千问 Qwen-Plus | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen-plus` |
| 通义千问 Qwen-Max | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen-max` |
| DeepSeek | `https://api.deepseek.com` | `deepseek-chat` |
| OpenAI GPT-4o | `https://api.openai.com/v1` | `gpt-4o` |

## 📄 开源协议

CC BY-NC-SA 4.0

## 🙏 致谢

- [LangChain](https://github.com/langchain-ai/langchain) - LLM 应用开发框架
- [LangGraph](https://github.com/langchain-ai/langgraph) - 多 Agent 状态图框架
- [高德地图开放平台](https://lbs.amap.com/) - 地图服务
- [ChromaDB](https://www.trychroma.com/) - 向量数据库
- [Ant Design Vue](https://antdv.com/) - UI 组件库

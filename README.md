# api-key-balancer

`api_key_balancer` 提供一个简单的 OpenAI API Key 负载均衡与失败重试调度器，
可以帮助你在拥有多把 API Key 时分散请求压力，并在出现异常时自动切换。

## 特性

- 🔄 **自动负载均衡**：跨多个 API Key 分发请求
- 🔁 **智能重试机制**：请求失败时自动重试
- 📊 **实时监控看板**：CLI 和 Web 两种方式实时监控
- ⏱️ **时间窗口过滤**：可配置时间窗口查看最近的成功率
- 🧵 **多线程处理**：每个 Key 可配置独立的工作线程
- 🛡️ **健康检测**：自动标记异常 Key 并告警

## 安装

```bash
pip install api-key-balancer
```

如果需要使用 CLI 看板功能：

```bash
pip install api-key-balancer[dashboard]
```

如果需要使用 Web 看板功能：

```bash
pip install api-key-balancer[web]
```

如果你在本地开发本项目，推荐使用 [uv](https://github.com/astral-sh/uv)：

```bash
uv sync --all-extras --dev
```

## Quick Start

### 基本使用

```python
from api_key_balancer import OpenAIAPIBalancer

# 初始化 balancer
balancer = OpenAIAPIBalancer([
    "sk-your-key-1",
    "sk-your-key-2",
    "sk-your-key-3",
])

# 提交请求
request_id = balancer.submit_chat_completion(
    messages=[{"role": "user", "content": "Hello, how are you?"}],
    model="gpt-4o-mini",
    max_retries=3,  # 失败后最多重试 3 次
)

# 等待所有请求完成
balancer.wait_for_all()

# 获取结果
result = balancer.get_result(request_id)
if result.result:
    print(result.result.choices[0].message.content)
else:
    print(f"Error: {result.error}")

# 关闭 balancer
balancer.shutdown()
```

### 使用 CLI 看板监控

```python
from api_key_balancer import OpenAIAPIBalancer

# 启用实时 CLI 看板
balancer = OpenAIAPIBalancer(
    api_keys=["sk-key-1", "sk-key-2", "sk-key-3"],
    enable_dashboard=True,           # 启用 CLI 看板
    dashboard_refresh_rate=1.0,      # 每秒刷新一次
)

# 提交请求...
for i in range(100):
    balancer.submit_chat_completion(
        messages=[{"role": "user", "content": f"Request {i}"}],
        model="gpt-4o-mini",
    )

# CLI 看板会实时显示每个 Key 的：
# - 请求总数、成功数、失败数
# - 成功率百分比
# - 健康状态（✓ OK / ⚠ WARNING / ⚠ ERROR）
# - 最近的错误信息

balancer.wait_for_all()
balancer.shutdown()
```

### 使用 Web 看板监控

```python
from api_key_balancer import OpenAIAPIBalancer

# 启用 Web 看板（推荐）
balancer = OpenAIAPIBalancer(
    api_keys=["sk-key-1", "sk-key-2", "sk-key-3"],
    enable_web_dashboard=True,       # 启用 Web 看板
    web_dashboard_host="127.0.0.1",  # 监听地址
    web_dashboard_port=8000,         # 端口
)

# Web 看板会在 http://127.0.0.1:8000 启动
# 在浏览器中打开查看实时监控

# 提交请求...
for i in range(100):
    balancer.submit_chat_completion(
        messages=[{"role": "user", "content": f"Request {i}"}],
        model="gpt-4o-mini",
    )

# Web 看板特性：
# ✅ 现代化的 Web UI
# ✅ 实时 WebSocket 更新
# ✅ 时间窗口过滤（5分钟/10分钟/30分钟/1小时/2小时/5小时/1天）
# ✅ 可视化进度条和状态指示器
# ✅ 支持多浏览器标签页同时访问

balancer.wait_for_all()
balancer.shutdown()
```

### 运行 Demo（无需真实 API Key）

我们提供了交互式 Demo，无需真实 API Key 即可体验功能：

**CLI 看板 Demo:**
```bash
uv add rich
uv run python examples/dashboard_demo.py
```

**Web 看板 Demo:**
```bash
uv add fastapi uvicorn[standard] websockets
uv run python examples/web_dashboard_demo.py
# 然后在浏览器中打开 http://127.0.0.1:8000
```

Demo 会模拟三个不同健康状态的 Key：
- `key-1`: ~95% 成功率（健康）
- `key-2`: ~80% 成功率（警告）
- `key-3`: ~40% 成功率（错误，触发告警）

## 高级功能

### Web 看板时间窗口过滤

Web 看板支持时间窗口过滤，可以查看指定时间段内的成功率，自动忽略过期的错误：

```python
balancer = OpenAIAPIBalancer(
    api_keys=["sk-key-1", "sk-key-2"],
    enable_web_dashboard=True,
)

# 在 Web 界面中选择时间窗口：
# - 最近 5 分钟
# - 最近 10 分钟
# - 最近 30 分钟
# - 最近 1 小时（默认）
# - 最近 2 小时
# - 最近 5 小时
# - 最近 1 天
# - 所有时间
```

**使用场景示例**：
- 某个 Key 在 1 小时前出现大量错误
- 但最近 10 分钟内运行正常
- 选择"最近 10 分钟"窗口后，该 Key 会显示为健康状态
- 旧错误被自动过滤，帮助你关注当前状态

### 配置多线程

每个 API Key 可以配置独立的工作线程数：

```python
balancer = OpenAIAPIBalancer(
    api_keys=["sk-key-1", "sk-key-2", "sk-key-3"],
    threads_per_key=2,  # 每个 Key 使用 2 个线程
)

# 或者为每个 Key 配置不同的线程数
balancer = OpenAIAPIBalancer(
    api_keys=["sk-key-1", "sk-key-2", "sk-key-3"],
    threads_per_key=[3, 2, 1],  # key-1 用 3 个线程，key-2 用 2 个，key-3 用 1 个
)

# 或者使用字典按 Key 配置
balancer = OpenAIAPIBalancer(
    api_keys=["sk-key-1", "sk-key-2"],
    threads_per_key={
        "sk-key-1": 5,  # 高优先级 Key
        "sk-key-2": 1,  # 备用 Key
    }
)
```

### 同时使用 CLI 和 Web 看板

```python
balancer = OpenAIAPIBalancer(
    api_keys=["sk-key-1", "sk-key-2"],
    enable_dashboard=True,           # CLI 看板
    enable_web_dashboard=True,       # Web 看板
    web_dashboard_port=8000,
)

# 现在你可以：
# 1. 在终端查看 CLI 看板实时更新
# 2. 在浏览器访问 http://127.0.0.1:8000 查看 Web 看板
# 3. 两者数据同步，互不干扰
```

## API 参考

### OpenAIAPIBalancer

主要参数：

- `api_keys` (List[str]): OpenAI API Key 列表
- `max_queue_size` (int): 请求队列最大容量，默认 1000
- `threads_per_key` (int | List[int] | Dict[str, int]): 每个 Key 的工作线程数
- `enable_dashboard` (bool): 是否启用 CLI 看板，默认 False
- `dashboard_refresh_rate` (float): CLI 看板刷新频率（秒），默认 1.0
- `enable_web_dashboard` (bool): 是否启用 Web 看板，默认 False
- `web_dashboard_host` (str): Web 看板监听地址，默认 "127.0.0.1"
- `web_dashboard_port` (int): Web 看板端口，默认 8000

主要方法：

- `submit_chat_completion(**kwargs)`: 提交聊天补全请求
- `get_result(request_id)`: 获取请求结果
- `wait_for_all()`: 等待所有请求完成
- `get_statistics()`: 获取统计信息
- `shutdown(wait=True)`: 关闭 balancer

### Web 看板时间窗口选项

- `all`: 所有时间
- `5m`: 最近 5 分钟
- `10m`: 最近 10 分钟
- `30m`: 最近 30 分钟
- `1h`: 最近 1 小时（默认）
- `2h`: 最近 2 小时
- `5h`: 最近 5 小时
- `1d`: 最近 1 天

## 测试

```bash
uv run pytest
```

## License

MIT

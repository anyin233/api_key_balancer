# api-key-balancer

`api_key_balancer` 提供一个简单的 OpenAI API Key 轮询与失败重试调度器，
可以帮助你在拥有多把 API Key 时分散请求压力，并在出现异常时自动切换。

## 安装

```bash
pip install api-key-balancer
```

如果需要使用看板功能，安装时包含 dashboard 额外依赖：

```bash
pip install api-key-balancer[dashboard]
```

如果你在本地开发本项目，推荐使用 [uv](https://github.com/astral-sh/uv)：

```bash
uv sync --all-extras --dev
```

## 快速开始

```python
from api_key_balancer import OpenAIAPIBalancer

balancer = OpenAIAPIBalancer([
    "your-key-1",
    "your-key-2",
])

request_id = balancer.submit_chat_completion(
    messages=[{"role": "user", "content": "Hello"}],
    model="gpt-4o-mini",
)

balancer.wait_for_all()
result = balancer.get_result(request_id)

print(result.result)

balancer.shutdown()
```

## 实时看板监控

`api_key_balancer` 提供了一个实时看板功能，可以监控每个 API Key 的使用情况和健康状态。

### 启用看板

在初始化 balancer 时设置 `enable_dashboard=True`：

```python
from api_key_balancer import OpenAIAPIBalancer

balancer = OpenAIAPIBalancer(
    ["your-key-1", "your-key-2"],
    enable_dashboard=True,           # 启用看板
    dashboard_refresh_rate=1.0,      # 刷新频率（秒）
)

# 提交请求...
request_id = balancer.submit_chat_completion(
    messages=[{"role": "user", "content": "Hello"}],
    model="gpt-4o-mini",
)

# 看板会在后台实时更新，显示：
# - 每个 Key 的请求总数、成功数、失败数
# - 成功率统计
# - Key 的健康状态（正常/警告/错误）
# - 最近的错误信息和时间

balancer.wait_for_all()
balancer.shutdown()  # 自动关闭看板
```

### 看板功能特性

看板会实时显示：

1. **总体统计**：
   - 总请求数
   - 工作线程数
   - 待处理请求数

2. **每个 Key 的指标**：
   - Key ID（脱敏显示）
   - 状态指示器：
     - ✓ OK（绿色）：一切正常
     - ⚠ WARNING（黄色）：有失败请求但未超过阈值
     - ⚠ ERROR（红色）：连续失败超过阈值，Key 可能有问题
   - 总请求数、成功数、失败数
   - 成功率百分比
   - 最近的错误信息和发生时间

3. **健康预警**：
   - 底部显示所有出错的 Key
   - 自动检测连续失败（默认阈值 5 次）
   - 提示用户检查可能有问题的 Key

### 手动控制看板

你也可以单独创建和控制看板：

```python
from api_key_balancer import OpenAIAPIBalancer, BalancerDashboard

balancer = OpenAIAPIBalancer(["key-1", "key-2"])

# 手动创建看板
dashboard = BalancerDashboard(
    balancer,
    refresh_rate=1.0,      # 刷新频率
    error_threshold=5,     # 连续失败阈值
)

# 启动看板
dashboard.start()

# ... 使用 balancer ...

# 停止看板
dashboard.stop()
balancer.shutdown()
```

### 看板 Demo（无需真实 API）

我们提供了一个交互式 Demo，无需真实的 API Key 即可体验看板功能：

```bash
# 进入项目目录
cd api_key_balancer

# 确保安装了 rich 依赖
uv add rich

# 运行 Demo
uv run python examples/dashboard_demo.py
```

Demo 特性：
- ✅ **无需 API Key**：使用模拟客户端，不消耗真实配额
- 📊 **真实场景模拟**：三个 Key 分别模拟健康、警告、错误三种状态
- 🎯 **自动运行**：持续提交请求，实时展示看板动态更新
- 🎨 **完整功能**：展示所有看板特性（状态指示、成功率、错误追踪等）

Demo 会模拟：
- `key-1`: 约 95% 成功率（健康状态）
- `key-2`: 约 80% 成功率（警告状态）
- `key-3`: 约 40% 成功率（错误状态，触发告警）

按 `Ctrl+C` 停止 Demo 并查看最终统计。

## 测试

```bash
uv run pytest
```

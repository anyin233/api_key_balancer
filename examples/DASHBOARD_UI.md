# Dashboard 界面说明

## 看板布局

看板使用全屏终端界面，分为三个主要区域：

```
╔══════════════════════════════════════════════════════════════════╗
║                         【头部区域】                              ║
║  API Key Balancer Dashboard | Total Requests: 42 | Workers: 3   ║
║                        | Pending: 5                               ║
╠══════════════════════════════════════════════════════════════════╣
║                         【主体区域】                              ║
║                                                                   ║
║  ┌───────────────── API Key Metrics ──────────────────┐         ║
║  │ Key ID    │ Status │ Total │ Success │ Failed │... │         ║
║  ├───────────┼────────┼───────┼─────────┼────────┼────┤         ║
║  │ sk-1...  │  ✓ OK  │  100  │   95    │   5    │... │         ║
║  │ sk-2...  │ ⚠ WARN │   80  │   64    │  16    │... │         ║
║  │ sk-3...  │ ⚠ ERR  │   50  │   20    │  30    │... │         ║
║  └───────────┴────────┴───────┴─────────┴────────┴────┘         ║
║                                                                   ║
╠══════════════════════════════════════════════════════════════════╣
║                         【底部区域】                              ║
║  ⚠ WARNING: Keys with errors: sk-3...abc                        ║
║  | Last update: 14:23:45                                         ║
╚══════════════════════════════════════════════════════════════════╝
```

## 区域详解

### 1. 头部区域（Header）

显示全局统计信息：

- **Total Requests**: 已提交的总请求数
- **Workers**: 活动的工作线程数量
- **Pending**: 队列中等待处理的请求数

颜色：蓝底白字

---

### 2. 主体区域（Body）

核心指标表格，包含以下列：

#### 列说明

| 列名 | 说明 | 示例 |
|------|------|------|
| **Key ID** | API Key 脱敏显示 | `sk-1a2b...xyz9` |
| **Status** | 健康状态指示器 | ✓ OK / ⚠ WARNING / ⚠ ERROR |
| **Total** | 总请求数 | `150` |
| **Success** | 成功请求数 | `145` |
| **Failed** | 失败请求数 | `5` |
| **Success Rate** | 成功率百分比 | `96.7%` |
| **Last Error** | 最近错误及时间 | `Rate limit (15s ago)` |

#### 状态颜色编码

- **✓ OK** (绿色): 无失败或失败很少
- **⚠ WARNING** (黄色): 有失败但未超过阈值
- **⚠ ERROR** (红色): 连续失败超过阈值（默认 5 次）

---

### 3. 底部区域（Footer）

显示警报和更新时间：

- **正常状态**:
  ```
  ✓ All keys operational | Last update: 14:23:45
  ```

- **有问题的 Key**:
  ```
  ⚠ WARNING: Keys with errors: sk-demo-key-2, sk-demo-key-3
  | Last update: 14:23:45
  ```

颜色：蓝底白字

---

## 交互特性

### 自动刷新

- 默认每秒刷新一次（可配置）
- 无需手动操作，自动更新所有指标
- 刷新时保持界面稳定，无闪烁

### 实时统计

所有数据从 balancer 实时获取：

```python
stats = balancer.get_statistics()
```

包括：
- 每个 worker 的处理计数
- 每个 worker 的失败计数
- 队列状态
- 活跃状态

### 错误检测机制

智能错误追踪：

1. **连续错误计数**: 跟踪每个 Key 连续失败的次数
2. **阈值触发**: 超过阈值（默认 5 次）标记为 ERROR
3. **自动恢复**: 成功请求会逐步清除错误计数
4. **时间戳**: 记录最后一次错误的时间

---

## 终端要求

### 推荐配置

- **最小尺寸**: 80 列 × 24 行
- **推荐尺寸**: 100 列 × 30 行或更大
- **颜色支持**: 需支持 256 色或 True Color

### 兼容的终端

✅ 完全支持:
- iTerm2 (macOS)
- Windows Terminal (Windows 10+)
- GNOME Terminal (Linux)
- Alacritty (跨平台)
- Kitty (跨平台)
- Hyper (跨平台)

⚠️ 部分支持:
- macOS Terminal.app (基本功能正常，部分特殊字符可能显示异常)
- CMD (Windows) - 建议使用 Windows Terminal

❌ 不支持:
- 非交互式终端
- 不支持 ANSI 转义序列的终端

---

## 示例截图说明

### 场景 1: 全部正常

```
API Key Balancer Dashboard | Total Requests: 100 | Workers: 3 | Pending: 0

┌─────────────────────── API Key Metrics ───────────────────────┐
│ Key ID        │ Status  │ Total │ Success │ Failed │ Rate    │
├───────────────┼─────────┼───────┼─────────┼────────┼─────────┤
│ sk-1a...xyz   │ ✓ OK    │  35   │   35    │   0    │ 100.0%  │
│ sk-2b...abc   │ ✓ OK    │  33   │   33    │   0    │ 100.0%  │
│ sk-3c...def   │ ✓ OK    │  32   │   32    │   0    │ 100.0%  │
└───────────────┴─────────┴───────┴─────────┴────────┴─────────┘

✓ All keys operational | Last update: 14:30:15
```

### 场景 2: 部分警告

```
API Key Balancer Dashboard | Total Requests: 150 | Workers: 3 | Pending: 3

┌─────────────────────── API Key Metrics ───────────────────────┐
│ Key ID        │ Status     │ Total │ Success │ Failed │ Rate  │
├───────────────┼────────────┼───────┼─────────┼────────┼───────┤
│ sk-1a...xyz   │ ✓ OK       │  50   │   49    │   1    │ 98.0% │
│ sk-2b...abc   │ ⚠ WARNING  │  50   │   42    │   8    │ 84.0% │
│ sk-3c...def   │ ✓ OK       │  50   │   48    │   2    │ 96.0% │
└───────────────┴────────────┴───────┴─────────┴────────┴───────┘

✓ All keys operational | Last update: 14:35:22
```

### 场景 3: 严重错误

```
API Key Balancer Dashboard | Total Requests: 200 | Workers: 3 | Pending: 15

┌─────────────────────── API Key Metrics ────────────────────────────┐
│ Key ID      │ Status    │ Total │ Success │ Failed │ Rate  │ Error │
├─────────────┼───────────┼───────┼─────────┼────────┼───────┼───────┤
│ sk-1a...xyz │ ✓ OK      │  70   │   68    │   2    │ 97.1% │   -   │
│ sk-2b...abc │ ⚠ WARNING │  65   │   52    │  13    │ 80.0% │ Rate  │
│ sk-3c...def │ ⚠ ERROR   │  65   │   26    │  39    │ 40.0% │ API   │
└─────────────┴───────────┴───────┴─────────┴────────┴───────┴───────┘

⚠ WARNING: Keys with errors: sk-3c...def | Last update: 14:40:33
```

---

## 配置选项

### 初始化参数

```python
balancer = OpenAIAPIBalancer(
    api_keys=["key1", "key2", "key3"],
    enable_dashboard=True,          # 启用看板
    dashboard_refresh_rate=1.0,     # 刷新间隔（秒）
)
```

### Dashboard 类参数

```python
dashboard = BalancerDashboard(
    balancer=balancer,
    refresh_rate=1.0,               # 刷新频率（秒）
    error_threshold=5,              # 连续错误阈值
)
```

---

## 性能说明

- **CPU 占用**: 极低（<1%）
- **内存占用**: 约 10-20 MB
- **刷新开销**: 每次刷新耗时 <10ms
- **对主程序影响**: 几乎为零（独立线程）

---

## 故障排查

### 看板不显示

1. 检查 `rich` 是否已安装: `uv add rich`
2. 确认终端支持 ANSI 颜色
3. 终端窗口足够大

### 显示混乱

1. 调整终端窗口大小（至少 80×24）
2. 使用现代终端（推荐 iTerm2、Windows Terminal）
3. 检查终端编码设置（应为 UTF-8）

### 数据不更新

1. 确认 balancer 正在处理请求
2. 检查 `refresh_rate` 设置是否合理
3. 查看是否有 Python 异常输出

---

## 高级技巧

### 1. 调整刷新频率

快速活动时使用更高频率：

```python
dashboard = BalancerDashboard(balancer, refresh_rate=0.5)  # 0.5 秒
```

慢速监控时降低频率：

```python
dashboard = BalancerDashboard(balancer, refresh_rate=5.0)  # 5 秒
```

### 2. 调整错误阈值

严格监控（更敏感）：

```python
dashboard = BalancerDashboard(balancer, error_threshold=3)
```

宽松监控（更容忍失败）：

```python
dashboard = BalancerDashboard(balancer, error_threshold=10)
```

### 3. 结合日志使用

看板显示实时状态，日志记录详细历史：

```python
import logging
logging.basicConfig(level=logging.INFO)

balancer = OpenAIAPIBalancer(
    api_keys=keys,
    enable_dashboard=True,
)
```

看板和日志互补，提供完整的监控视图。

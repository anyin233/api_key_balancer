# Dashboard Demo Examples

这个目录包含了演示看板功能的示例脚本。

## 文件说明

### `dashboard_demo.py` - 交互式看板演示（推荐）

**无需真实 API Key 的完整演示**

这个脚本使用模拟的 OpenAI 客户端，让你无需消耗真实配额就能体验看板的所有功能。

#### 运行方式

```bash
# 在项目根目录执行
uv run python examples/dashboard_demo.py
```

#### 特性

- ✅ **零成本**：完全不需要真实 API Key，使用 mock 客户端
- 📊 **真实场景**：模拟三种不同健康状态的 API Key
- 🎯 **自动化**：持续提交请求，展示实时更新
- 🎨 **完整功能**：演示所有看板特性

#### 模拟场景

- **Key 1** (`sk-demo-key-1-healthy`): 95% 成功率 → 健康状态 ✓
- **Key 2** (`sk-demo-key-2-warning`): 80% 成功率 → 警告状态 ⚠
- **Key 3** (`sk-demo-key-3-error`): 40% 成功率 → 错误状态 ⚠

#### 预期效果

运行后你将看到：

1. 欢迎横幅和使用说明
2. 实时更新的看板界面，显示：
   - 头部：总请求数、工作线程数、待处理队列
   - 表格：每个 Key 的详细指标
   - 底部：健康预警信息
3. Key 3 会快速触发错误警报（红色）
4. Key 2 会显示黄色警告
5. Key 1 保持绿色健康状态

按 `Ctrl+C` 停止，查看完整统计数据。

---

### `dashboard_example.py` - 真实 API 示例

**需要真实 API Key 的示例**

这个脚本展示如何在实际项目中使用看板功能。

#### 运行方式

```bash
# 设置环境变量
export OPENAI_API_KEY_1="sk-your-first-key"
export OPENAI_API_KEY_2="sk-your-second-key"
export OPENAI_API_KEY_3="sk-your-third-key"

# 运行示例
uv run python examples/dashboard_example.py
```

#### 注意

- 需要有效的 OpenAI API Key
- 会消耗少量配额（约 10 个请求）
- 适合验证真实 API 集成

---

## 依赖要求

所有 Demo 都需要 `rich` 库：

```bash
# 使用 uv
uv add rich

# 或使用 pip
pip install rich
```

## 故障排查

### 错误：`ImportError: Dashboard requires 'rich' library`

**解决方案**：安装 rich 库
```bash
uv add rich
```

### 错误：`ModuleNotFoundError: No module named 'api_key_balancer'`

**解决方案**：确保在项目根目录运行，或先安装包
```bash
# 在项目根目录
uv sync
```

### Demo 无法启动或显示异常

**解决方案**：
1. 确保终端支持彩色输出
2. 终端窗口足够大（建议至少 80x24）
3. 使用现代终端（如 iTerm2、Windows Terminal、GNOME Terminal）

## 更多信息

查看主 [README.md](../README.md) 了解完整的 API 文档和使用指南。

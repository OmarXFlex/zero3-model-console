# ZERO 3W Console UI 3.0

七页浅色界面以提供的设计图为视觉基准：白色导航、浅灰工作区、绿色操作强调、细线边框和分区卡片。保持原生 ES modules、Flask CSP、同源请求及 Basic Auth，不新增前端依赖。

## 路由与实际接口

| 页面 | 路由 | 复用 |
| --- | --- | --- |
| 首页 | #/home | GET /api/device, /api/models, /api/deployments |
| 模型管理 | #/models | 模型 CRUD、ONNX 检查、RKNN 张量规格编辑 |
| 模型转换 | #/conversion | 环境检查、任务预约、ONNX / RKNN 两阶段转换、下载及保留 |
| 部署运行 | #/deployments | 部署创建、启动、停止、删除 |
| 数据集测试 | #/dataset | 已启动实例的 NPY / NPZ 批测、任务轮询、JSONL 下载 |
| 推理监控 | #/monitor | 单样本 NPY / NPZ 推理、结构图、原始张量；浏览器会话内最近单样本耗时 |
| 系统设置 | #/settings | 设备及转换环境状态、运行日志链接（只读） |

兼容旧路由 #/debug（原单样本和批测同页）、#/device、#/logs。每个模型版本最多一个实例，不假设 ONNX 文件可以直接在 NPU 运行。PyTorch 导出仍需要 model.py + state_dict；RKNN 编译不提供后端未支持的参数。数据集测试不假设特定模型任务。

## 待补接口（建议契约，尚未实现或调用）

- GET /api/device/metrics：cpu_percent、npu_percent（不可用时 null）、memory_used_bytes、memory_total_bytes、disk_used_bytes、disk_total_bytes、sampled_at。必须区分远端板卡与管理服务宿主机。
- GET /api/deployments/{id}/metrics：fps、latency_ms、uptime_seconds、sample_count、series；定义采样窗口，不能将单次耗时倒数冒充持续吞吐率。
- GET /api/deployments/{id}/inference-history：分页持久化推理记录与可选结果引用；目前仅保留页面会话内实际单样本响应摘要。
- 数据集精度指标：新增明确任务类型、标注格式、预处理与后处理适配器后，提供 accuracy / mAP / precision / recall。现有批测仍为原始张量推理。
- GET /api/settings 与 PATCH /api/settings：授权、字段验证、危险操作确认、配置生效及回滚机制；不放宽现有同源/认证策略，不在网页显示令牌或密码。
- 转换产物直接入库：服务端原子导入产物并校验 RKNN 输入输出规格；当前仍使用下载后导入，ONNX 产物可直接衔接第二步。

缺失数据使用“— / 待接口接入”，不提供伪造数值或虚假的保存成功反馈。参考图中的物体检测、ZIP / mAP 和任意并发配置仅作为后续视觉需求，不改变当前通用张量接口。

## 验收
保留现有 Chromium 浏览器回归测试。需在真实 ZERO 3W 上验证 CPU / NPU、转换镜像及批测；监控待接口完成后再验证实时曲线。
# 参与开发

先阅读[测试范围](docs/TESTS.md)、[安全要求](SECURITY.md)与[许可边界](THIRD_PARTY.md)。最有帮助的反馈是一个能脱离原设备和账号重现的问题。请提供系统和 Python 版本、安装配置、期望结果、实际结果以及去除个人信息的最小输入。

## 本地复现

```powershell
.\install.cmd dev
.\tools\check.ps1
.\tools\accept.ps1
```

完整套件需要 ARM 工具链和可创建 OpenGL 上下文的 Windows 桌面。可选的本机 Codex 与 MCP 集成分开测试。设备回调使用替代数据。禁止把真实账号、目标板写入或下单作为默认测试步骤。`-PublishDocs` 只更新本地截图与样例导出目录，使用后须审查文件。上传前排除测试进程产生的个人配置。

跨板卡改动先运行 `.\.venv\Scripts\python.exe -I -X utf8 tools/setup_boards.py --test f103 uno mega pico c3`。缺工具时根据[板卡手册](docs/BOARDS.md)补齐所选目标。设 `$env:BENCHLAB_TEST_TARGETS="all"` 后运行验收，检查跳过项和失败项。未安装全部工具时如实写明已测的板型。

## 模块边界

- `lab/intake.py`、`lab/lesson.py`、`lab/logic.py` 处理普通对话、参数、解题和候选，生成项目必须已有用户方向。
- `lab/spec.py`、`lab/circuit.py`、`lab/harness.py` 管理定义与硬件映射。新增设备先做严格校验，给出正向、冲突与越界输入。
- 新增主控从 `lab/targets.py` 和 `lab/selection.py` 开始。按实际板卡提供引脚和电气约束、工具探测与安装、适配层、目标镜像解析、回放与导出。用同一输入跨板比较，再测试异常路径、旧工程复验和交接后重建。缺少真实执行路径时停在方案阶段。不要按项目标题选择板卡或生成验收答案。
- `lab/pipeline.py`、`lab/fixture.py`、`lab/fwgen.py` 生成并检验产物。参考计算不能简单照抄待测代码。修改模型后更新 `lab/evidence.py` 参与摘要的模块清单。新增平台不得复用不相关的仿真。
- `lab/desk.py`、`lab/app.py` 与图形组件保留离线入口。可选依赖只能按需加载。新操作要说明下一步和失败恢复方法。检查小屏、中文路径、缺设备和重启。
- `lab/systems.py` 与 `lab/coupling.py` 负责跨工程重跑和有限的联动仿真。测试输入变更时旧结果必须失效。
- `lab/hardware.py` 的实机访问与 `bench.py` 的软件路径分离。不能因为软件通过而代填实测。
- `lab/exchange.py` 按允许清单恢复源码。新增可导出文件时同步检查路径、类型、大小、公式字段、权限和隐私。

## 提交前

补充最小示例、具体版本和验证命令。保留失败的回归用例，更新手册和截图。在一次性目录里复测解压包。绝不包含本地账号、硬件备份、原厂受限资料或无权发布的设计。引入新包或资产时记录来源、用途和许可，并复核传递依赖。涉及仿真与实物的功能须分别列出测试证据。

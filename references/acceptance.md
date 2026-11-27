# 验收记录：paper-layout-translate

历史验收日期：2026-11-25。环境：Windows、独立 Python 3.12.14、BabelDOC 0.7.1。下述“通过”指该次实际运行；文档脱敏与复现说明的修订不构成一次新的引擎测试。

## 已完成的真实链路

自编两页英文 PDF → BabelDOC collect → 当前聊天 AI 翻译 40 个唯一请求（2 个模式代码显式保留）→ BabelDOC render → 中文/并排双语 PDF → PyMuPDF 文字与页面检查 → 逐页 PNG 目视检查。

历史原文件 SHA256：`c3ca2d4bf1afc8cd55968af75413fc90eb471feedb23957e0a32674c0ab916a1`。这是当时文件的摘要，不要求重新生成的 PDF 字节摘要相同。

- 单语两页，每页 595×842 pt；双语两页，每页并排原文与译文。
- 中文可提取、可检索“引言”；两页分别含 377、382 个中文字符，没有页面外文字块。
- 已逐项审阅 40 条请求的原文及译文，并分别查看两页单语、两页双语预览；双栏、公式、图、图注和表格未见遮盖或裁切。
- 两个公式区域以相同分辨率渲染，像素逐字节相同；插图内容摘要相同。图像内部英文仍保留，原生文字图注和表头已翻译。
- 表格模式 A/B、数值 0.91、0.95、40 保留；原始文件哈希未变化。
- 另用真实引擎处理物理第 2 页，产出一个保持原尺寸的中文页，内容标记正确；另行查看其预览。

## 回归检查

[回归脚本](../scripts/test_adapter.py)在该次最终运行中执行 15 个测试并通过，覆盖真实 PDF 可搜索、原文件保护、公式与图像保留、真实指定页处理、同任务重收集保留译文、缺译拒绝、重复 ID、占位符损坏、原文添空白、意外新增请求记录、哈希变化、输入输出路径冲突，以及真实扫描文件与缺打开密码时的异常预检。

其中缺译、重复 ID 等包含单元边界检查；“意外新增请求记录”检查的是翻译回调的 missing 集合，不代表对所有引擎漂移场景都做过端到端测试。真实导出块的缺译与占位符损坏均在 render 前明确拒绝，且未改写上一成功结果记录。发布流程将两份 PDF 先写入临时目录，再重命名到唯一输出目录，最后原子更新结果记录。

## 范围与未验证项

这是自制小样本的功能验收，不是任意论文质量的承诺。该次未测试用户真实论文、长篇文档、复杂跨页表格、特殊数学字体或额外 API 后端。Skill 没有 OCR；扫描件只验证拒绝与诊断行为。没有完成基于模型的 Skill 触发率或有无 Skill 对照评估，不提供成功率推断。

## 完整复现

以下是可重跑流程，**不是本次文档修订已执行的结果**。先按[安装说明](../README.md#安装windows--powershell)安装依赖，再在包含 `SKILL.md` 和 `scripts/` 的**仓库根目录**打开 PowerShell。

所有样本与任务写到仓库外的临时目录；用户 PDF 也应放在仓库外，且不能位于任务目录中。此处只生成自编测试 PDF，不使用用户论文。使用一个尚不存在的工作目录；如果示例目录已存在，改成新的目录名，不覆盖旧任务。

```powershell
$ErrorActionPreference = 'Stop'
$skillRoot = (Get-Location).Path
$workRoot = Join-Path ([IO.Path]::GetTempPath()) 'paper-layout-demo'
$python = Join-Path $skillRoot '.venv\Scripts\python.exe'
$driver = Join-Path $skillRoot 'scripts\paper_translate.py'
$demoPdf = Join-Path $workRoot 'demo.pdf'
$demoJob = Join-Path $workRoot 'demo-job'
$referenceTranslations = Join-Path $skillRoot 'evals\fixtures\demo-translations.json'

if (-not (Test-Path -LiteralPath $driver -PathType Leaf)) {
    throw '请从仓库根目录运行。'
}
if (Test-Path -LiteralPath $workRoot) {
    throw '示例工作目录已存在；请改用新的目录名，避免覆盖旧任务。'
}
New-Item -ItemType Directory -Path $workRoot | Out-Null

& $python $driver doctor
if ($LASTEXITCODE -ne 0) { throw 'doctor 失败。' }

& $python (Join-Path $skillRoot 'scripts\make_demo.py') $demoPdf
if ($LASTEXITCODE -ne 0) { throw 'make_demo 失败。' }

& $python $driver prepare $demoPdf --job $demoJob
if ($LASTEXITCODE -ne 0) { throw 'prepare 失败。' }

# 回归脚本会读取 demo-job/translations.json，render 本身不会复制译文文件。
Copy-Item -LiteralPath $referenceTranslations -Destination (Join-Path $demoJob 'translations.json')

& $python $driver render --job $demoJob --translations evals/fixtures/demo-translations.json
if ($LASTEXITCODE -ne 0) { throw 'render 失败。' }

& $python $driver verify --job $demoJob
if ($LASTEXITCODE -ne 0) { throw 'verify 失败。' }

& $python (Join-Path $skillRoot 'scripts\test_adapter.py') --fixture $workRoot
if ($LASTEXITCODE -ne 0) { throw '回归检查失败；请按实际日志定位。' }
```

[样本生成器](../scripts/make_demo.py)会拒绝覆盖已有 PDF。[参考译文](../evals/fixtures/demo-translations.json)的 ID 按源文文本确定，只能用于当前自编样本，不能作为用户论文译文；若源文或引擎请求发生变化，须按实际导出重新核对，不能跳过校验。

`--fixture` 必须指向包含 `demo.pdf` 与 `demo-job/` 的根目录，不能直接指向 `demo-job/`。在运行回归脚本前，任务中必须已有 `result.json`、`segments.json`、`translations.json` 和 `qa.json`。复制译文文件是 fixture 契约的一部分；render 即使读取仓库中的参考译文，也不会自动建立这份任务内文件。

回归脚本还会在 fixture 根目录创建 `page2-job/`，通过真实引擎重跑第 2 页，检查 1 页输出、595×842 pt 尺寸、文字标记和重收集保留译文；它也会向 `demo-job/` 写入故意无效的译文文件来测试拒绝行为。这些都是运行产物，不应提交到仓库。

复现时以实际退出码、控制台输出和生成文件为准。检查 `demo-job/result.json` 中的实际 PDF 路径及 `demo-job/qa.json`，再逐页查看 `demo-job/previews/` 的原文、中文、双语预览，以及 `page2-job/previews/` 的指定页预览。自动回归不会替代目视检查，也不会自动复现历史的 40 条人工语义审阅。

[详细操作与限制](usage.md) · [评估定义](../evals/evals.json)

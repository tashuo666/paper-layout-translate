# paper-layout-translate

把有文字层的英文论文 PDF 翻译为简体中文，尽量保留原分栏、公式、插图和版式，输出可搜索、可复制的中文 PDF 和并排双语 PDF；支持指定物理页码。

这是一个供 AI 代理使用的文件适配器：锁定的 **BabelDOC 0.7.1** 负责解析与排版，当前聊天 AI 读取导出的 JSON、逐条翻译，再由脚本回填。CLI 不会自动连接聊天会话，也不读取会话凭据；不需要额外翻译 API Key。聊天 AI 通常仍通过网络服务运行，因此这不等于全文离线翻译。

## 安装（Windows / PowerShell）

下载或克隆仓库后，在**仓库根目录**打开 PowerShell。先安装 `uv`；已有时跳过此步：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
```

安装后重新打开 PowerShell，回到仓库根目录，再运行：

```powershell
$skillRoot = (Get-Location).Path
uv --version
powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $skillRoot 'scripts\setup.ps1')
$python = Join-Path $skillRoot '.venv\Scripts\python.exe'
$driver = Join-Path $skillRoot 'scripts\paper_translate.py'
& $python $driver doctor
```

[安装脚本](scripts/setup.ps1)使用 uv 建立独立的托管 Python 3.12 环境，并安装[锁定依赖](requirements.txt)。首次运行可能下载 Python、依赖、布局模型和字体；可给安装脚本加 `-Warmup` 预下载引擎资产。uv 安装方式另见[官方文档](https://docs.astral.sh/uv/getting-started/installation/)。

## 翻译一份 PDF

以下仍从仓库根运行。把用户 PDF 放在**仓库外**，且放在任务目录外；这里约定将它放入临时工作目录并命名为 `paper.pdf`。命令不会替你复制用户文件。

```powershell
$workRoot = Join-Path ([IO.Path]::GetTempPath()) 'paper-layout-demo'
$inputPdf = Join-Path $workRoot 'paper.pdf'
$job = Join-Path $workRoot 'trial-job'
& $python $driver inspect $inputPdf
& $python $driver prepare $inputPdf --job $job --pages '1-2'
```

先确认预检通过，并选择两页试译；只有一页时用 `--pages '1'`。页码从 1 起，可写成 `1-2,4`。省略 `--pages` 会处理全文，应在试译通过且已获全文授权后使用新的任务目录。

让当前聊天 AI 读取任务中的 `segments.json`，按原 `id` 翻译每条 `source`，完整保留公式及样式占位符，把结果写为 UTF-8 的 `translations.json`。格式和校验规则见[详细用法](references/usage.md)。这一步必须实际完成，不能直接把空译文交给 render。

```powershell
$translations = Join-Path $job 'translations.json'
& $python $driver render --job $job --translations $translations
& $python $driver verify --job $job
```

每一步成功后再继续。最终 PDF 的实际路径记录在任务中的 `result.json`；自动检查和逐页预览分别在 `qa.json`、`previews/`。交付前须逐页对照原文、中文和双语预览，检查分栏、公式、图表、裁切、重叠，并抽查翻译准确性。

## 范围与验证

- 不含 OCR；扫描件或文字层不足的页面会停止并要求诊断。
- 图像内部英文可能保留；复杂表格、跨页内容和特殊字体需要逐页核查，不保证百分百还原。
- 随附自编两页样本、参考译文和回归测试；历史验证只覆盖记录中的范围，不代表任意论文均通过。

[Skill 入口](SKILL.md) · [详细用法](references/usage.md) · [历史验收与完整复现命令](references/acceptance.md) · [评估定义](evals/evals.json)

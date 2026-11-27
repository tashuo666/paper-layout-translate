# 实现与上游

此 Skill 是当前聊天 AI 与 BabelDOC 之间的文件适配层，不是 WPS 插件，不调用 WPS 接口。它复用真实开源引擎，不声称重新实现 PDFMathTranslate 或 BabelDOC。

- BabelDOC 0.7.1： https://github.com/funstory-ai/BabelDOC （AGPL-3.0，遵循上游许可证）
- PDFMathTranslate-next： https://github.com/PDFMathTranslate-next/PDFMathTranslate-next （AGPL-3.0）
- BabelDOC 官方 Python API 说明： https://github.com/funstory-ai/BabelDOC#python-api 。上游将直接接口视为内部 API；此适配层因此严格锁定版本。

交付包不包含 Python 环境、第三方源码副本、模型、字体或任何凭据；安装脚本从包仓库安装上游依赖。引擎首次运行可能下载其公开字体和布局模型。默认文字翻译由当前会话 AI 完成，不请求额外的翻译 API。

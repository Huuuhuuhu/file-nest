# File Nest

个人文件与文本管理工具，支持上传、下载、分享和跨设备复制文本。

界面沿用 FileBrowser Quantum 的视觉基础，文件传输由原版 Copyparty 驱动。没有后台参数页面，没有文件预览、转码和缩略图服务；运行时不需要 Docker、Node 服务或外部数据库。

## 能做什么

- **文件**：拖放、多文件和文件夹上传；分块校验、自动重试、暂停和续传；新建文件夹、重命名、移动、复制、删除和搜索；列表与网格视图。
- **下载与分享**：原文件下载、目录和多选打包下载；分享页面、直接下载链接；有效期、可选密码、取消分享。带密码的分享先在分享页面解锁。
- **文本**：统一使用带格式工具的编辑器，直接粘贴保存，另一个设备打开后复制。Markdown 源码保持原样，富文本保留常用格式；列表卡片直接显示正文格式。保存成功后关闭弹窗并提示“已保存”。
- **富文本图片**：保存浏览器能够取得的图片数据。无法取得的图片会明确标出，不假装保存成功。
- **日常体验**：中文、手机布局、浅色/深色外观、键盘搜索、明确的错误提示。敏感操作需要在界面中确认。

文本正文的展示属于文本功能。普通上传文件点击即下载，不提供 PDF、图片、音视频或 Office 预览。

## 本地运行

需要 Python 3.11+。构建前端需要 Node.js 22.12+，当前验证使用 Node.js 24。构建完后只运行 Python。

Windows PowerShell，在项目目录执行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd ci
npm.cmd run build
.\.venv\Scripts\python.exe -m file_nest
```

打开 **http://127.0.0.1:8765**，第一次访问设置自己的密码。密码大小写和空格按原样处理，不会自动转成小写。后续可运行 `./start-local.ps1` 启动。

Linux/macOS 使用 `python3` 创建虚拟环境，将上述 Python 路径替换为 `.venv/bin/python`，并使用 `npm` 代替 `npm.cmd`。

需要另一个本地端口时运行 `python -m file_nest --port 8767`。界面不会展示这些运维参数。

## 数据放在哪里

默认数据目录是项目内的 `.local/`，也可通过 `--data /绝对路径` 指定。

```text
file-nest/
├── src/                 Vue 界面与上传/剪贴板适配
├── file_nest/           Python 运行器与应用接口
├── dist/                构建好的静态界面
├── .venv/               Python 依赖
└── .local/              私人运行数据，已被 Git 忽略
    ├── files/           实际上传文件（保留原目录结构）
    ├── assets/          文本附带的图片
    └── state/           文本/分享/会话数据库、密码哈希、文件索引和运行日志
```

文件数据由 Copyparty 管理，文本元数据保存在 SQLite 中；没有把文件内容塞进数据库。备份时先停服务，然后复制整个数据目录。只备份 `files/` 不包含文本和分享记录。

初始账号是个人单账号模型。应用数据没有额外做静态加密；密码采用 Copyparty 的 scrypt 哈希。Linux 下数据目录使用私有权限。分享密码是访问控制，不代表文件被加密。

## 上传、文本和分享的具体行为

**上传**默认保留同名内容，由 Copyparty 生成不冲突的名称。未完成的任务在刷新页面后需要重新选择同一文件，已上传的数据块会被识别，不从头重传。取消队列任务会停止本次传输；未完成数据遵循 Copyparty 的恢复状态管理。

已完成的传输记录保存在当前浏览器，刷新或关闭页面后仍保留，直到手动移除或“清除已完成”。清除记录不会删除文件。记录不跨浏览器同步；清除网站数据也会清除本地记录。如果浏览器拒绝存储或存储空间不足，界面会明确提示。

**文本编辑**没有模式切换。粘贴 Markdown 源码、代码或普通文字时保留字面内容，不会自动将 `##` 转成标题；需要设置格式时直接使用工具栏。未改正文时保留原始剪贴板文本，包括空格、缩进、大小写和换行。实际编辑及操作系统剪贴板可能使用自己的换行表示，后台不主动转换存储内容。

**富文本**支持标题、粗斜体、下划线/删除线、列表、引用、代码块、链接、表格、常用颜色和字体样式、图片。先清理危险 HTML，再保存。初次粘贴保留清理后的 HTML 与原始纯文本表示；实际编辑后由 Tiptap 生成新的正文。图片仅允许 PNG/JPEG/GIF/WebP，不抓取任意服务器内网地址。网页图片通过浏览器正常访问能力取得，不能取得的内容会在正文标记。

一条文本最多 2 MB 纯文本，内嵌图片合计最多 12 MB。普通文件上传不受这个文本大小限制。

**分享**是可撤销的链接。文本分享展示当前保存的内容；修改文本会反映到分享页，删除文本会使分享失效。文件分享由 Copyparty 的原生权限执行，网关再次校验有效期和分享密码。链接只开放所选文件或目录；共享整个目录会包含目录的后续变化。

## 部署到服务器时

本次只完成本地工程，还没有修改服务器或创建 GitHub 仓库。以后部署时可按 `server-port-deploy` 技能组织在部署账号的 `~/apps/file-nest/`。

1. 安装运行依赖并构建静态界面。
2. 在服务器终端执行 `python -m file_nest init`，通过隐藏输入设置密码；不要把真实密码写进命令、Git 或 README。
3. 用 systemd 运行 `python -m file_nest --port <分配的本地端口>`，保持监听回环地址。
4. 用已有网关反向代理并配置 HTTPS。大文件上传需关闭请求缓冲、放宽请求体大小/读取超时；传递真实 Host、`X-Forwarded-Proto`。仅信任本机代理传入的转发信息。

Copyparty 内部端口会自动分配，只监听回环地址，不应对公网开放。证书、进程管理、数据目录权限仍由部署层负责。公网 HTTPS 也是浏览器完整剪贴板能力的前提。

## 复用与结构

| 部分 | 来源与方式 |
| --- | --- |
| 文件内核 | Copyparty 1.20.23，通过 HTTP 接口使用，不修改上游服务 |
| 上传协议 | 提取并适配 Copyparty up2k 分块规则、摘要编码和握手流程 |
| 界面基础 | Quantum 的颜色变量、按钮样式、加载组件、文件大小工具；按本应用重新组织页面 |
| 文本编辑 | Tiptap / ProseMirror 及其现有扩展 |
| HTML 安全处理 | 前端 DOMPurify，后端 nh3 |
| 剪贴板兼容 | 原生 Clipboard API，缺少异步 HTML 写入时使用 clipboard-polyfill 的现有兼容路径 |
| 图标、框架和服务 | Lucide、Vue、Starlette、Uvicorn、HTTPX、SQLite |

新代码集中在界面与协议适配、文本业务、分享入口和运行管理。没有复制 Quantum 的 Go 后台，也没有另写一个文件传输内核。具体来源、版本和许可证见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## 测试与开发

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
.\.venv\Scripts\python.exe -m pytest
npm.cmd test
npm.cmd run build
npx.cmd playwright install webkit
npm.cmd run test:e2e
```

浏览器测试使用本机 Chrome 和 Playwright WebKit；Linux CI 可安装 Playwright Chromium 后调整对应 channel。测试服务使用独立的临时数据目录，不使用日常的 `.local/` 数据。

后端测试启动真实 Copyparty，验证续传、完整性、权限、过期和撤销等行为。浏览器测试包含页面交互、文本格式、附件、移动布局与实际剪贴板链路；不会打开私人 IDE、飞书或其他聊天应用。测试会写入专门的测试剪贴板内容。

Windows 上的 Playwright WebKit 不具备 HTML 剪贴板支持，因此对应测试验证错误提示；不能把它当作 iPhone Safari 真机富文本复制已通过。验证范围和测量结果见 [docs/validation.md](docs/validation.md)。

开发界面时先启动 Python 服务，再运行 `npm run dev`。交付运行使用 `npm run build` 生成的静态界面。

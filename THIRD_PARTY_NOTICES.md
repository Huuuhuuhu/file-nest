# 第三方来源与复用说明

本项目没有把上游项目描述为自己的原创。新增代码按 Apache-2.0 许可；以下第三方代码继续遵守各自许可证。

## FileBrowser Quantum

- 来源：https://github.com/gtsteffaniak/filebrowser
- 版本：v1.5.6-stable，提交 `5d9b4df2a21d1ba4a6af481181a7402cb5cbb5ca`。
- 许可证：Apache-2.0，全文见 `licenses/QUANTUM-APACHE-2.0.txt`。
- 从 `frontend/src/css/_variables.css`、`_buttons.css`、`components/LoadingSpinner.vue`、`utils/filesizes.js` 复制到 `src/vendor/quantum/`，仅清理行尾空白，保留原实现。外围样式在 `src/style.css` 中覆盖和补充。
- 文件列表、导航、文本与分享页面是依据讨论后的范围编写的适配界面，不能称为完整 Quantum 前端的无修改移植。
- 不使用 Quantum 名称、商标或标志暗示官方背书。
- `src/droppedFiles.ts` 的目录分批读取方法适配自 `frontend/src/utils/upload.js`，转换为 TypeScript 并用于文件/空目录收集；保留循环读取到空批次的行为。
- `src/fileDrag.ts` 的内部拖放、选中项处理及目标高亮交互适配自 `frontend/src/components/files/ListingItem.vue` 与 `Breadcrumbs.vue`；改为 Vue 组合式函数，使用本次拖动令牌和账号校验区分内部移动与外部上传，并接入 `src/fileOperations.ts` 的共享移动队列。

## Copyparty

- 来源：https://github.com/9001/copyparty
- 版本：1.20.23，提交 `ad9994bef37b4dc513647932b0f99e8659ea5fbb`。
- 许可证：MIT，全文见 `licenses/COPYPARTY-MIT.txt`；版权声明保留在许可证内。
- 通过 PyPI 安装未经修改的上游包。其捆绑文件继续遵守该包自带的相应声明。
- `src/up2k.ts` 的确定性分块算法、SHA-512 前 33 字节标识和上传握手流程，提取/改写自 `copyparty/web/up2k.js`。
- 改动：TypeScript 模块化、移除原 DOM/全局状态依赖；接入 Vue 状态、队列、进度、取消/暂停、重试和应用代理路径。没有声称全部浏览器上传代码原封不动复用。
- 账号密码哈希直接调用包内 `copyparty.pwhash.PWHash`，登录和实际文件权限继续由上游实现执行。

## 包管理器依赖

前端依赖及其确切版本锁定在 `package-lock.json`；Python 运行依赖锁定在 `requirements.txt`。发布时应同时保留包中自带的许可证。

| 组件 | 用途 | 上游许可证 |
| --- | --- | --- |
| Vue | 界面响应式与组件 | MIT |
| Tiptap / ProseMirror | 富文本编辑与常用扩展 | MIT |
| DOMPurify | 浏览器端 HTML 清理 | Apache-2.0 或 MPL-2.0，采用 Apache-2.0 |
| clipboard-polyfill | 文本与 HTML 复制兼容路径 | MIT |
| Lucide | 图标组件 | ISC；部分 Feather 衍生图标为 MIT，见附带全文 |
| Starlette / Uvicorn / HTTPX | 应用路由与流式 HTTP | BSD-3-Clause |
| nh3 / ammonia | 后端 HTML 清理 | MIT 等包内声明 |
| Pillow | 头像格式校验、解码、尺寸调整与重新编码 | MIT-CMU / HPND 及包内各组件声明 |
| Copyparty 依赖 Jinja2 / MarkupSafe | 上游模板功能 | BSD-3-Clause |

`licenses/` 保留直接复制源码和前端分发涉及的主要许可全文。构建时 `scripts/licenses.mjs` 会把这些声明以及已安装前端运行依赖携带的 LICENSE/NOTICE 文件汇集到 `dist/`。

`clipboard-polyfill` 4.1.1 的已发布 `package.json` 声明 MIT 许可，作者为 Lucas Garron；该版本 npm 包没有附带独立 LICENSE 文件，构建记录会如实注明此情况，保留作者、来源和许可元数据。

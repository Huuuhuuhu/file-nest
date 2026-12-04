# 验证范围

每个阶段执行 `python -m pytest`、`npm test`、`npx vue-tsc --noEmit`、`npm run build`，以及相关 Playwright 用例。发布前执行完整的 `npx playwright test --timeout=90000`。

| 层级 | 验证内容 |
| --- | --- |
| 后端与真实 Copyparty | 账号隔离、旧库迁移、分享脱敏/解锁/撤销、下载 MIME 与 UTF-8 文件名、HEAD/Range、打包限额和故障、配额预留与取消、内容去重、缩略图、正文附件、SQLite 并发与索引、异步快照和符号链接边界 |
| 前端单元 | SHA-512 协议、Worker 复用及回退、有界并发、上传两阶段调度、目录缓存、滑动测速、文件夹分批读取、剪贴板清洗与字面文本 |
| 桌面 Chrome / 移动 WebKit | 私有及分享播放、图片和纯文本预览、HTML 网页交互与源码切换、清单保存及临时存储、沙箱内的 Blob Worker、地图外跳和非白名单资源拦截、缩略图失败、上传胶囊、暗色截图、目录和传输操作、拖放重试、2,400 项列表滚动恢复和区间多选、跨标签页登录同步 |
| Linux 部署验收 | 使用部署契约检查可选加速、默认 ACL、私有子树隔离、HTTPS 与真实应用/反向代理身份。主机实测结果保存在主机部署清单。 |

自动化移动测试使用 iPhone 视口的 WebKit。Windows WebKit 的系统富文本剪贴板用例按平台能力跳过。真实设备的解码器和系统剪贴板能力取决于浏览器和操作系统。

## 历史 Windows 资源测量

`scripts/measure_runtime.py` 启动独立数据目录，统计 Python 网关和 Copyparty 整个进程树 RSS 总和，不包含浏览器、Node 或测试驱动本身。

| 指标 | 本机测量 |
| --- | --- |
| 空闲进程 RSS 总和 | 164.1 MiB |
| 32 MiB 文件上传/下载期间采样峰值 | 168.7 MiB |
| 下载 SHA-256 校验 | 与原内容一致 |

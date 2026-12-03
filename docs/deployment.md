# 部署与原地升级

## 运行条件

使用 Python 3.11 或以上版本、持久化本地文件系统和单个网关进程。安装 `requirements.txt`，保留锁定的 PyPI Copyparty 原包。前端需要 Node.js 22.12 或以上版本来执行 `npm ci` 和 `npm run build`。运行主机可以直接使用同一版本的 `dist/`。浏览器上传与剪贴板功能需要 HTTPS 或本机安全上下文。

首次部署时，以应用运行身份执行 `python -m file_nest init --data <data_dir>`。服务启动命令为 `python -m file_nest --host 127.0.0.1 --port <port> --data <data_dir>`。网关管理仅监听回环的 Copyparty 子进程。

更新前停止本应用并按现有备份策略保存整个数据目录。在固定应用目录更新代码、依赖和前端产物，沿用原数据路径及启动身份。启动时 SQLite 自动原地迁移。保留 `files/`、`users/`、`assets/` 与 `state/`，包括索引、身份、会话、文本和分享。已有安装直接启动。

## 传输与可选加速

`FILE_NEST_ACCEL_PREFIX` 默认空。此时鉴权后的单文件下载和播放由网关本地直读，支持 HEAD 和 Range。使用 Nginx sendfile 时，将其设为以斜线开头的独立内部 URL 前缀，以下占位符 `<accel_prefix>` 包含开头的斜线。应用必须与反向代理看到同一份文件。打包和需要原生分享映射的请求继续流式转发。图片缩略图按需生成，可执行的 FFmpeg 允许生成视频缩略图。应用运行账号的 PATH 中同时存在 `ffprobe` 和 `ffmpeg` 时，播放器可按需读取 MKV/WebM 内嵌文本字幕。选中的字幕转换为 WebVTT，进程内按文件版本缓存，音视频继续走原下载链路。可在支持 CoW 的文件系统上设 `FILE_NEST_REFLINK=1` 让 Copyparty 尝试克隆文件。

在已有 HTTPS 虚拟主机内替换占位符。内部位置必须设置 `internal;`，别名和位置均保留结尾斜线。

```nginx
location ^~ <accel_prefix>/ {
    internal;
    alias <data_dir>/;
    disable_symlinks on;
    sendfile on;
    add_header X-Content-Type-Options nosniff always;
    add_header Cache-Control no-store always;
}
location / {
    proxy_pass http://127.0.0.1:<port>;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Forwarded-For $remote_addr;
    client_max_body_size 0;
    proxy_request_buffering off;
    proxy_buffering off;
    proxy_read_timeout 1h;
    proxy_send_timeout 1h;
    send_timeout 1h;
}
```

按最长允许空闲时间设置代理与外部网关超时。测试配置后再 reload。保留应用生成的 Content-Type、Content-Disposition、Range 与缓存头。部署层负责 TLS、续期、真实客户端地址及请求体策略。

## 文件系统访问

| 位置 | 部署账号 | 应用运行账号 | 反向代理账号（启用加速） |
| --- | --- | --- | --- |
| `<app_dir>`、依赖及启动配置 | 管理、更新 | 只读、执行 | 无 |
| `<data_dir>`、`users/`、账号父目录 | 部署维护 | 创建和管理子树 | 仅穿越，无目录列表权限 |
| `<data_dir>/files/` | 部署维护 | 读写 | 只读文件、遍历目录 |
| `<data_dir>/users/*/files/` | 部署维护 | 读写 | 只读文件、遍历目录 |
| `<data_dir>/state/`、数据库和索引 | 受信维护 | 私有读写 | 禁止读取和穿越 |
| `<data_dir>/assets/`、文本附件 | 受信维护 | 私有读写 | 禁止读取和穿越 |

使用专用无特权应用身份。以下 POSIX ACL 示例在 shell 中用实际绝对路径及反向代理工作进程身份设置 `data` 与 `proxy_user`。先核对目录与挂载点。只对用户文件子树递归授权。状态和附件目录使用 0700，其敏感文件使用 0600。

```sh
setfacl -m "u:$proxy_user:--x" "$data" "$data/users"
setfacl -m "d:u:$proxy_user:r-x,d:g::---,d:o::---" "$data/users"
for account in "$data"/users/*; do
    [ -d "$account/files" ] || continue
    setfacl -m "u:$proxy_user:--x" "$account"
done
for volume in "$data/files" "$data"/users/*/files; do
    [ -d "$volume" ] || continue
    find "$volume" -xdev -type d -exec setfacl -m "u:$proxy_user:r-x,d:u:$proxy_user:r-x,d:g::---,d:o::---" {} +
    find "$volume" -xdev -type f -exec setfacl -m "u:$proxy_user:r--" {} +
done
```

新账号目录的 0710 创建模式将有效权限收窄为穿越，同时将默认 ACL 传给 0750 的文件根目录。原生文件与子目录分别使用 0640 和 0750。保持数据根目录没有面向代理的默认 ACL，避免权限传播到私有子树。未启用加速时，应用创建私有目录和文件，代理只需要连接回环端口。

## 验收

1. 以应用运行账号检查代码、依赖、服务配置只读，持久化目录可写，再通过应用新建文件夹并上传测试文件。
2. 以实际反向代理工作进程身份检查既有文件、新注册账号和新上传文件。以下每条命令都应成功。

   ```sh
   runuser -u "$proxy_user" -- test -r "$existing_file"
   runuser -u "$proxy_user" -- test -r "$new_file"
   runuser -u "$proxy_user" -- test ! -w "$new_file"
   runuser -u "$proxy_user" -- test ! -r "$data/users"
   runuser -u "$proxy_user" -- test ! -x "$data/state"
   runuser -u "$proxy_user" -- test ! -r "$data/state/app.db"
   runuser -u "$proxy_user" -- test ! -x "$data/assets"
   ```

3. 从公网直访 `<origin><accel_prefix>/<一个已存在文件的相对路径>` 应返回 404。通过已登录会话对公开网关的 `/engine/files/<path>?play` 或 `?dl` 做 HEAD 和带 `Range: bytes=0-31` 的 GET。检查 206、Content-Range、32 字节内容和原文件名。相同授权请求直接到回环网关时应获得内部跳转头。
4. 检查分享未解锁的元数据、解锁与撤销，以及浏览器预览、拖动播放和断网缩略图回退。清理验收文件和账号。

import argparse
import asyncio
import getpass
import os

import uvicorn

from .app import create_app
from .config import Settings
from .engine import Engine


def main():
    parser = argparse.ArgumentParser(description="File Nest 本地文件与文本中转")
    parser.add_argument("command", nargs="?", choices=["serve", "init"], default="serve")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--data", help="数据目录；默认项目内 .local")
    args = parser.parse_args()
    if args.data:
        os.environ["FILE_NEST_DATA"] = args.data
    settings = Settings.local()
    settings.prepare()
    if args.command == "init":
        if settings.identity():
            parser.error("已初始化")
        username = input("用户名: ")
        password = getpass.getpass("设置密码（10–64 字节）: ")
        if password != getpass.getpass("再次输入: "):
            parser.error("两次密码不一致")
        async def initialize():
            engine = Engine(settings)
            try:
                await engine.initialize(password, username)
            finally:
                await engine.close()
        asyncio.run(initialize())
        print("初始化完成。")
        return
    settings.allow_setup = args.host in ("127.0.0.1", "::1", "localhost")
    if not settings.allow_setup and not settings.identity():
        parser.error("对外监听前，请先运行 python -m file_nest init")
    uvicorn.run(create_app(settings), host=args.host, port=args.port, access_log=False, proxy_headers=True, forwarded_allow_ips="127.0.0.1,::1")


if __name__ == "__main__":
    main()

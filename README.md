# 思源 · 西交大学习工作台

聚合学堂作业、教学周课表和图书馆空座信息。桌面和手机共用校园水彩风格的界面。

[打开在线演示](https://pyruvate-ml.github.io/siyuan-campus-workbench/) · [下载 Windows 项目](https://github.com/Pyruvate-ML/siyuan-campus-workbench/releases/latest)

在线演示使用随版本发布的合成数据，可筛选作业、切换教学周、查看楼层和座位。个人校园账号的登录、采集与设备管理在 Windows 本机运行。

## Windows 启动

1. 安装 Python 3.10 或更高版本，解压 Release 中的 Windows ZIP。
2. 双击 `setup.cmd` 安装项目依赖和浏览器。
3. 双击 `demo.cmd` 查看演示数据，或双击 `start.cmd` 使用本机账户模式。两种模式共用 8091 端口，每次启动一个。
4. 在浏览器打开 <http://127.0.0.1:8091/>。关闭服务窗口即可停止。

本机版使用 FastAPI 和 SQLite。正式数据保存在当前 Windows 用户的本地应用数据目录，演示数据保存在项目的 `.runtime` 目录。校园插画和标识的来源说明见 [素材清单](src/web/assets/campus/manifest.json)。

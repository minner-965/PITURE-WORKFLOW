# Motion Canvas 工作台

双击项目根目录“打开 Motion Canvas.cmd”，访问 http://127.0.0.1:3063/。项目入口 `src/project.ts`，当前场景 `src/scenes/box-insert.tsx`。视频设置为 1080×1080、30 fps。在 Video Settings 中选择 Video (FFmpeg)，然后点击 Render。每次启动编辑器都输出到独立的 `output/<启动时间>/project.mp4`。同一次启动内重复导出会覆盖该文件，请先保存需要的版本。

在本目录运行以下命令。

```powershell
F:\codex\WechatVideo\_kit\runtime\node\bin\node.exe render.mjs --output F:\path\video.mp4
F:\codex\WechatVideo\_kit\runtime\node\bin\node.exe render.mjs --output F:\path\video.mp4 --replace
```

支持相对路径。默认拒绝覆盖，显式 `--replace` 则先在目标目录的独立临时目录完成导出，再通过同盘重命名替换。失败时保留旧文件。命令使用项目渲染设置与场景实际时长。当前无音频，输出 H.264/yuv420p MP4。官方 Renderer 包含终点帧，帧数以实际验收为准。项目搬迁时保持 `_kit` 相对目录。

依赖来源和固定版本如下，完整依赖锁定于 `yarn.lock`。安装使用工具包 Node 与 Yarn 1.22.22。

- [Motion Canvas](https://github.com/motion-canvas/motion-canvas)，MIT 许可证。`@motion-canvas/2d`、`core`、`ui`、`vite-plugin` 和 `ffmpeg` 均为 3.17.2。实际入口为 `src/project.ts`、`vite.config.js`、官方 `Renderer.render` 和 `@motion-canvas/ffmpeg` 插件。
- [Vite](https://github.com/vitejs/vite)，MIT 许可证，版本 5.4.21。
- [Playwright](https://github.com/microsoft/playwright)，Apache-2.0 许可证。使用 `playwright-core` 1.55.0 调用工具包 Chrome。
- [FFmpeg](https://ffmpeg.org/) 由官方插件通过 `@ffmpeg-installer/ffmpeg` 1.1.0 调用 Windows x64 二进制 4.1.0。二进制许可见该包的 LICENSE。

入口会等待本工程就绪后打开浏览器。重复双击会复用已运行服务。命令行验收可传入 -NoOpen。若 3063 被其他服务占用，入口报错并保留该服务。


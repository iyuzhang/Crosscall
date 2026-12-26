# Crosscall · 让 Linux 进程调用 Windows DLL

[English home](README.md) · **[阅读中文全文](windows-linux/README.zh-CN.md)** · **[Read in English](windows-linux/README.md)** · [查看实验记录](windows-linux/experiments/README.zh-CN.md)

在同一个原版 Linux FFmpeg 进程里，两个 Windows 编解码组件都请求了 `libogg-0.dll`。Vorbis 调到了 Windows DLL，Theora 却经过一层接口适配，调到了 Linux 的 `libogg.so.0`。调试器在进程 596517 里捕捉到了这两条路径。

![Linux FFmpeg 进程中，两个 Windows 调用方对同一 DLL 名称的请求分别落到了 Windows 和 Linux 实现。](assets/ogg-zh.svg)

Crosscall 是一次跨操作系统混合进程实验。我们想知道，能否**为每一条依赖关系单独选择平台**。实验在 Ubuntu x86-64 上进行。我们为单个进程生成同名的 Linux 共享库，由它转换调用方式，再把请求交给指定版本的 Windows x64 组件。CPU 直接执行 DLL 的机器码。下表中的实验没有依赖 Wine、Windows 虚拟机或指令翻译。

| 实验 | 记录显示 |
| --- | --- |
| [一个 FFmpeg 进程](windows-linux/experiments/ffmpeg/trace.txt) | 硬件断点命中 19 个不同的 Windows DLL，其中 4 个由其他 DLL 调用。 |
| [原版 CPython 调用 SQLite 官网的 Windows DLL](windows-linux/experiments/sqlite/upstream.json) | 2,056 行目录数据与 Linux 对照一致。回调实验还验证了 8 次 SQLite 重入。 |
| [九个库各自选择平台](windows-linux/experiments/ffmpeg/grid.json) | 遍历 512 种组合，记录 3,072 个解码结果的摘要。 |
| [十二个全新任务](windows-linux/experiments/admission/first.json) | 自动选出了 12 个候选 DLL，首次完整通过 **0/12**。改进后有 4 个单项通过。 |

[研究文章](windows-linux/README.zh-CN.md)会讲到，一个 32 字节的结构体为什么变成了 40 字节，为什么光看输出会误判，以及自动接入究竟卡在哪里。

## 核对数字

在仓库根目录执行以下命令，需要 Python 3.9 及以上版本，只使用标准库。

```sh
python3 -I -B -S windows-linux/experiments/verify.py
```

这是一个研究档案。仓库包括测量数据、跟踪记录节选和离线核验脚本。执行层源码、第三方二进制文件及原实验环境未随文发布。脚本可以核对记录，无法重跑 DLL 执行过程。

[Windows 与 Linux](windows-linux/README.zh-CN.md) 的预研于 2026 年 12 月结束。[macOS 与 Linux](macos-linux/) 仅预留目录。

研究记录由 [@iyuzhang](https://github.com/iyuzhang) 整理 · [引用信息](CITATION.cff)

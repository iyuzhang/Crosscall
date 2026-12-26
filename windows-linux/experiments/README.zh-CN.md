# 如何核对实验记录

[研究文章](../README.zh-CN.md) · [English](README.md) · [项目首页](../../README.zh-CN.md)

实验于 2026 年 12 月在 Ubuntu 24.04 x86-64 上进行，DLL 为 Windows x64 版本。这里汇集了**不同运行和不同代码版本**的结果。研究结束时，尚未用同一份最终构建对所有案例完成回归。

## 从一对结果开始

打开 [grid.json](ffmpeg/grid.json)，比较 `000000000` 和 `001000000`。只有第三位 Opus 发生切换，`opus_multistream_decode` 的调用标记从 0 变为 52。下表摘出三条流解码后摘要的前十二位。

| 选择位 | Opus | MP3 | Speex |
| --- | --- | --- | --- |
| `000000000` | `4fcc1875c1f8` | `b471f914ae2d` | `9430983d1966` |
| `001000000` | `36bd648bf817` | `bc394891d379` | `9430983d1966` |

`columns` 给出九个选择位和 `hits` 计数的顺序，0 代表 Linux，1 代表 Windows。每行的六个摘要按 `streams` 排列。`dependencies` 列出实验中检查的依赖条件，不能据此还原完整调用图。[配对图](../../assets/grid-zh.svg)中的 0 表示对这份输入没有观察到解码摘要变化。

在仓库根目录运行以下命令即可核对全部 512 种组合。需要 Python 3.9 及以上版本。

```sh
python3 -I -B -S windows-linux/experiments/verify.py
```

[核验脚本](verify.py)离线检查[文件摘要](SHA256SUMS)，解析断点记录，比较保存的输出，重新计算配对数量和耗时中位数。脚本不执行 DLL，也无法重新生成原始输出或证明日志的产生过程。仓库未包含执行层和原始二进制文件。

## 沿调用路径读记录

| 文件 | 解读方法 |
| --- | --- |
| [FFmpeg 跟踪](ffmpeg/trace.txt) · [组件清单](ffmpeg/images.json) | 按 `probe` 找硬件断点，按 `dll` 对代码段核对记录去重。`profile` 把直接替换的库和它的私有依赖归为一组。Theora 出现两次，只计一次。 |
| [九条输出流](ffmpeg/studio.json) | 同配置另一次运行。对照解码后的 `sha256` 和 `linux_sha256`。8 个工作线程仅统计经原型启动的线程。 |
| [Ogg 布局](ffmpeg/ogg-layout.json) · [依赖选择](routes.json) | `guest` 代表 Windows，`host` 代表 Linux。这里的签名中，`v` 是无返回值，`p` 是指针，`u` 和 `Q` 分别是 32 位和 64 位无符号整数，`i` 是 32 位有符号整数。`reviewed_policy` 包含人工确认的读写方向。`linux_calls` 只记录指定函数。 |
| [计时样本](ffmpeg/timings.json) · [x264 替代版本](ffmpeg/x264.json) | 分别是 48 帧的 Theora 测试和独立的 H.264 版本测试，均未计入 512 种组合。 |
| [Sqlean 扩展](sqlite/extensions.txt) · [Python 回调](callbacks.txt) | 早期原型。回调节选把相同的缓冲区地址替换成相同的 `bufN` 标记。不同回调可以复用一块缓冲区。 |
| [SQLite 对照和文档](sqlite/controls.json) · [官网构建](sqlite/upstream.json) | 对比 `database.native.result.database` 和 `comparisons.direct.database`。摘要针对排序后的查询结果。`reads` 是按位置读取服务的调用次数，不能等同于物理磁盘读取。 |
| [SQLite 接口清单](sqlite/interfaces.json) · [目录查询跟踪](sqlite/trace.txt) · [八种组合](sqlite/catalog.json) | 第一份列出匹配的接口和控制指令。跟踪用的是官网 SQLite，八种组合用的是 MSYS2 SQLite、LMDB 和 YAML。入口被命中过不代表所有参数组合都可用。 |

FFmpeg 组合实验使用 1 秒、320 × 192 像素、每秒 12 帧的 AV1 测试图案，以及 1 秒、48 kHz 采样率、编码为 Opus 的 440 Hz 测试音。九条流的实验还通过 libaom 读取了 AV1，另用了 Ogg Vorbis 输入。PDF、电子表格、XML 和 cJSON 的测试中用过专写的 Linux 客户端。生成 PDF 后比较两页的渲染结果，电子表格则检查 64 行明细、公式、缓存值和 ZIP 完整性。

## 每一批如何计数

[逐项台账](admission/history.csv)按指定调用方、指定发行包和工作任务记账。更换调用方或发行包另记。“后来通过”指改动后原任务曾经通过。不同批次的起点和验收方法有变化，第一批首次通过的唯一一项是一个很小的 CommonMark 测试。

| 批次 | 原任务数 | 首次通过 | 后来通过 |
| --- | ---: | ---: | ---: |
| 1 | 8 | 1 | 8 |
| 2 | 11 | 0 | 10 |
| 3 | 9 | 0 | 6 |
| 4 | 10 | 0 | 7 |
| 5 | 12 | 2 | 7 |
| 6 | 12 | 0 | 仅 4 个单项复测 |

早期的 `mdb_stat` 找不到可供替换的动态 LMDB 依赖，后续用 Python 调用 LMDB 属于另一个案例。有两个包没有 DLL。第五批的 `dmtxwrite` 在纯 Linux 对照阶段就异常退出。这些任务都留在台账里，不能据此估计任意 DLL 的兼容率。

### 最后一批

[固定任务](admission/tasks.txt) → [纯 Linux 对照](admission/native.txt) → [冻结文件清单](admission/frozen-files.sha256) → [选库](admission/selection.json) → [扫描诊断](admission/scan.txt) → [首次结果](admission/first.json) → [当时的重放节选](admission/replay.txt)

冻结清单标识了当时的 148 个本地输入文件，其中包括没有发布的源码。重放沿用了保存的接入计划，复现了最初的失败，不能算作又一次盲测。

| 后来的单项复测 | 当时观察到的结果 |
| --- | --- |
| [YAJL 正常输入](admission/retest-yajl-1.txt) · [截断输入](admission/retest-yajl-2.txt) | 接受多语言 JSON，在到达意外结尾时报错。 |
| [GIF](admission/retest-giflib-1.txt) | 读取 320 × 192 的画布及两帧的图像描述信息。 |
| [Pixman](admission/retest-pixman-1.txt) | 调整初始化后，第一页 691,200 字节的 RGB 数据与原生对照一致。 |
| [Xvid](admission/retest-xvidcore-1.txt) | 拒绝两次设置信号处理的请求。12 帧解码结果与原生对照相同。 |

复测文件保存了服务调用计数，表中的输出比较来自当日实验笔记。其余八项仍未通过，涉及 libmad 和 libcaca 的数据符号、zimg 和 Chromaprint 的 C++ 运行库依赖，以及 HDF5 的版本差异等。

## 材料来源

组合、九条流、计时、x264、依赖配置、SQLite 对照、官网构建、目录查询和最后一批首次结果的 JSON 均来自已保存的报告。组件清单、结构布局、接口列表、选库信息和 CSV 台账由本地计划或结果整理而来。调试记录节选保留了检查项、进程号、线程号和选定事件，去掉了机器地址和私人路径。图表根据归档数据绘制。校验和只用于检查公开文件是否变化，不代表第三方审计。

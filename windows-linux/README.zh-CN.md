# 一个 Linux FFmpeg 进程里，19 个 Windows DLL 是怎样跑起来的？

[Crosscall](../README.zh-CN.md) / Windows × Linux　·　[English](README.md)　·　[实验记录与核验方法](experiments/README.zh-CN.md)

**[@iyuzhang](https://github.com/iyuzhang) · 2026 年 12 月**

我最初想做一件很小的事。打开 Linux 版 SQLite 命令行，输入 `.load math.dll`，然后算个平方根。

我愿意为这件事写一个加载器。可如果每多一个 DLL，我就得重新写一遍它的接口，久而久之，自己维护的可能就是另一套移植工程。这个问题一路跟着我，从 SQLite 跟到了 FFmpeg。

后来，调试器在一个 Linux FFmpeg 进程里捕捉到了 19 个 Windows DLL 的代码执行。最值得看的是其中的两次调用。

![同一 FFmpeg 进程中，Windows Vorbis 调用 Windows Ogg，Windows Theora 通过适配层调用 Linux Ogg。](../assets/ogg-zh.svg)

Vorbis 解码器和 Theora 编码器都是 Windows 版本。它们的导入表里都写着 `libogg-0.dll`。Vorbis 读取数据时进入了 Windows Ogg 的 `oggpack_readinit`。Theora 写入数据时，`oggpackB_write` 却落在了 Linux 的 `libogg.so.0` 里。

这里命中了两个不同的函数，调用方请求的**库名却相同**。Crosscall 可以按调用方分别决定，谁来满足这个依赖。更换 Theora 的依赖时，Vorbis 可以继续使用原来的实现。[查看这次进程的断点记录](experiments/ffmpeg/trace.txt)

## 从一条 SQL 开始

最早的对照实验用过 Winelib，解决了专用宿主里能否互相回调的问题。后来我把限制收紧了。保留原版 Linux 程序和 Windows 发行文件，去掉 Wine、Winelib、Windows 虚拟机和指令翻译。本文以下的实验都在这一条件下进行，宿主是 Ubuntu 24.04 x86-64，客体是 Windows x64 DLL。

在最早的独立原型中，Linux SQLite 先加载一个我们写的 `sqwin.so`，再用它提供的 VFS 打开连接。下面是[当时的命令和结果](experiments/sqlite/extensions.txt)节选，需要当时的原型和固定版本的扩展。

```text
.load ./build/sqwin.so
.open file::memory:?vfs=sqwin
.load ./fixtures/0.30.0/math.dll
.load ./fixtures/0.30.0/text.dll
.load ./fixtures/0.30.0/regexp.dll
SELECT math_sqrt(regexp_substr(text_reverse('18号'), '[0-9]+')) AS result;
```

结果是 `9.0`。Windows 文本扩展把“18号”反转为“号81”，正则扩展取出“81”，数学扩展再开平方。三个扩展来自同一版 [Sqlean](https://github.com/nalgeon/sqlean/releases/tag/0.30.0)。把三个 DLL 串在同一条 SQL 里，还能检查后一个扩展能否直接使用前一个扩展交给 SQLite 的值。

[SQLite 的扩展机制](https://www.sqlite.org/loadext.html)帮了很大的忙。宿主和扩展已经约定了注册函数、取得参数和返回结果的方式。要检验这套思路能走多远，得走出这个接口。

下一步用的是 Linux Python 和手写的窄接口。Windows zlib 每解出一块 XML，就在解压函数返回前回调，Linux Expat 立刻消费这块数据。反过来，Windows Expat 解析文本时，也可以把字符片段交给 Linux xxHash。两条路径共观察到 6 次交接，每次交接前后的缓冲区地址和长度都相同。这只能说明被观察的那一步复用了内存，整条流水线里其他位置仍可能有复制。[回调跟踪节选](experiments/callbacks.txt)

## 让原版应用照常找库

如果每一个 Python 调用点都要改成自定义函数，使用者手上的其他软件怎么办？后来的原型把接入点移到了 Linux 动态链接器查找共享库的位置。

```text
准备阶段
Linux 程序与依赖的导入符号  +  Windows DLL 的导出与依赖  +  两端的 C 头文件
                                  ↓
                 匹配实际用到的接口，生成并编译私有 .so

一个 Linux 进程内
原版程序 → 私有 .so → Windows DLL ┬→ 另一个 Windows DLL
                                 ├→ 适配入口 → Linux .so
                                 └→ 受支持的 Windows 服务 → Linux 实现
```

以 Python 为例，原有的 `_sqlite3` 扩展仍然请求 `libsqlite3.so.0`。启动时，我们通过 [Linux 动态链接器的私有搜索路径](https://man7.org/linux/man-pages/man8/ld.so.8.html)让这个进程先找到生成的同名库。系统里的 SQLite 没动，普通启动的其他程序仍然使用原来的库。

扫描器沿程序的动态依赖收集真正被引用的符号，再用 Clang 分别按 Windows 和 Linux 目标解析候选头文件。它只为这批调用方需要的接口生成入口。一个名字出现在两边，最多说明值得继续检查。运行时还有几件事要做。

1. **核对文件。** 用摘要锁定经过检查的版本，按 [PE 格式](https://learn.microsoft.com/en-us/windows/win32/debug/pe-format)映射代码和数据，处理受支持的重定位、导入及初始化。
2. **转换调用。** 对普通整数和指针参数，[System V AMD64](https://www.ucw.cz/~hubicka/papers/abi/node10.html) 从 `RDI`、`RSI`、`RDX`、`RCX` 开始传，[Windows x64](https://learn.microsoft.com/en-us/cpp/build/x64-calling-convention?view=msvc-170) 从 `RCX`、`RDX`、`R8`、`R9` 开始传。回调还要反着走一遍。
3. **决定依赖去向。** 一个调用方所用的某个依赖，要么交给另一份固定版本的 Windows 库，要么把一组经核对的调用交给 Linux 实现。分配、修改、释放同一对象的操作需要协调，不能按函数名随意混配。
4. **补足运行环境。** 在实际用到的范围内提供文件、线程局部状态、锁和回调等能力。某些可选函数可以等到首次调用再明确拒绝。缺失的数据符号可能在装载时就被读取，不能一概推迟。

原版程序不用重新编译，准备阶段仍要运行扫描器和编译器。这里的透明性有明确范围。

## 两份一模一样的头文件声明，差了八个字节

Theora 调用的 [`oggpackB_write`](https://github.com/xiph/ogg/blob/master/include/ogg/ogg.h) 接收一个 `oggpack_buffer` 指针、一个 `unsigned long` 类型的数和一个位数。两端的 C 声明一致。问题出在 `long` 上。在这次用到的 [64 位 Windows 数据模型](https://learn.microsoft.com/en-us/windows/win32/winprog64/abstract-data-models)中它是 4 字节，在 Linux 端是 8 字节。

下表来自[实际生成的字段转换记录](experiments/ffmpeg/ogg-layout.json)。每一格依次给出字段起始偏移和宽度，单位均为字节。

| 字段 | Windows 偏移 / 宽度 | Linux 偏移 / 宽度 |
| --- | ---: | ---: |
| `endbyte` | 0 / 4 | 0 / 8 |
| `endbit` | 4 / 4 | 8 / 4 |
| `buffer` | 8 / 8 | 16 / 8 |
| `ptr` | 16 / 8 | 24 / 8 |
| `storage` | 24 / 4 | 32 / 8 |
| **结构体大小** | **32** | **40** |

如果把 Windows 结构体的地址直接传给 Linux，Linux 去偏移 16 处取 `buffer`，拿到的恰好是 Windows 的 `ptr`。两者都像是合法指针，程序甚至可能继续运行。

生成的适配函数在调用前准备一个 40 字节的临时对象，逐字段转换，调用 Linux 函数，返回时再把变化写回。64 位有符号值写回 32 位字段前检查范围。**字段在哪里**可以从两端头文件算出来。**哪些变化应当写回、哪些函数负责初始化**，这里仍有人工确认的规则。若被调用方会长期持有临时对象的地址，这个做法就不合适。

这种依赖替换可以单独验证。在另一次 Theora 编码实验里，选择 Linux Ogg 时桥上记录了 166,301 次写入。换回 Windows Ogg 后，桥上计数归零，两份输出解码得到的画面摘要一致。[四组调用方共 18 种依赖配置](experiments/routes.json)中，也有只加载了库却没用到具体功能的情况。装载本身不能算执行证据。

## 把 SQLite 换到另一边

这次 Windows 组件是数据库引擎本身。原版 Linux CPython 3.12 和它的 `_sqlite3` 扩展，使用了 [SQLite 官网发布的 Windows x64 3.55.0](https://www.sqlite.org/download.html)。这也让实验离开了此前主要使用的 [MSYS2 UCRT64](https://www.msys2.org/docs/environments/) 发行环境。

我们把同一份 `proj.db` 分别交给 Linux SQLite 3.45.1、MSYS2 的 Windows SQLite 和官网的 Windows DLL。对官网版本，又分别测试了内存反序列化和直接只读打开文件。

| 检查 | 观察结果 |
| --- | --- |
| 查询 `geodetic_crs` 并排序 | 2,056 行，结果摘要一致，`EPSG/4326` 均为 `WGS 84` |
| `PRAGMA quick_check` | 均返回 `ok` |
| 官网 DLL 的按位置读取次数 | 直接打开 4,029 次，内存路径 0 次 |
| 不授权文件或给错文件 | 两次均打开失败，按位置读取 0 次 |

[Linux 与 MSYS2 对照](experiments/sqlite/controls.json) · [官网 DLL 结果及文件摘要](experiments/sqlite/upstream.json)

更有意思的是，SQLite 还没把一行交还给 Python 时，Python 又进了 SQLite。测试注册了一个 SQL 函数，它从 LMDB 取出索引值，用 YAML 解析，再把名字交还给外层查询。每隔 257 行，回调还会在同一连接上发起一次查询，检查名字长度。

```text
Linux CPython
  └─ Windows SQLite · sqlite3_step
       └─ Linux Python 回调
            ├─ Windows LMDB · mdb_get
            ├─ Windows YAML · yaml_parser_parse
            ├─ Windows SQLite · 嵌套查询，共 8 次
            └─ Windows SQLite · sqlite3_result_text
```

[硬件断点](experiments/sqlite/trace.txt)记录了同一线程上四个函数的先后顺序，并命中了官网 DLL 的进程初始化与退出入口。[另一组使用 MSYS2 SQLite 的实验](experiments/sqlite/catalog.json)把三个组件的八种平台组合都跑了一遍，最终文本相同。

这里也能看出自动化的限度。两个 Windows SQLite 构建生成的 [88 个调用入口](experiments/sqlite/interfaces.json)一致。变参函数需要看具体指令，回调还要识别特殊值。例如 [`SQLITE_TRANSIENT`](https://www.sqlite.org/c3ref/bind_blob.html) 要求 SQLite 复制输入，不能把这个值当成真正的析构函数去调用。只看导出表根本看不到这层约定。

## 怎样证明 19 个 DLL 真的执行了

进程映射表里出现 DLL 文件名，还不足以说明 CPU 执行过其中的代码。FFmpeg 完全可能加载一个库，随后走另一条路径。我们用了两套相互补充的检查。

**先看指令去了哪里。** 根据原文件的导出表和进程里的映射位置计算函数地址，比较内存中的 `.text` 和文件中的代码字节。用 [GDB 硬件断点](https://www.sourceware.org/gdb/current/onlinedocs/gdb.html/Set-Breaks.html)观察这些地址，记录进程、线程，并检查返回地址所属的调用方。一次最多布置四个断点，命中一个就腾出位置给下一个。每个断点只要捕捉到一次符合条件的调用即可，日志里的 `hits 1` 不等于这个函数只运行了一次。

[同一个 FFmpeg 进程的记录](experiments/ffmpeg/trace.txt)里，15 个直接替换的库和 4 个下游库都有命中。按 DLL 名称去重，核对了 19,401,144 字节代码。Theora 在跟踪 Ogg 时又核对了一遍，只计一次。四个下游库是 Ogg、FreeType、FriBidi 和 libunibreak。[逐库版本、摘要和断点函数](experiments/ffmpeg/images.json)

**再看做出来的东西对不对。** 另一次相同配置的输出测试产生 6 个文件、9 条流，记录到 8 个由 Windows 组件发起并完成的工作线程。用独立的 Linux FFmpeg 解码后，与纯 Linux 对照相比，VP9、Speex、WebP、H.264、JPEG 2000 这 5 条的解码字节完全相同。Theora 画面之间的峰值信噪比为 42.23 dB。Opus、MP3 和 MP2 三条音频与对照的相关系数都高于 0.99998。[逐流数据](experiments/ffmpeg/studio.json)

这里的质量门槛是视频高于 39 dB、音频相关系数高于 0.999。后四条流通过了门槛，仍有字节差异。输入是短测试信号，不能据此评价长视频稳定性或主观音质。

### 只换一个库，输出会跟着变吗？

另一个实验只保留九个可切换的组件。每个组件都能选 Linux 或 Windows，一共 512 种组合。对每种组合，我们检查实际调用标记，再把六条输出流分别解码，得到 [3,072 个 SHA-256 摘要](experiments/ffmpeg/grid.json)。

把其他八个组件固定，只切换一个，每行就有 256 对可以直接比较的结果。

![只切换 Theora 时，256 对中的 Theora 输出均改变。只切换 Opus 时，Opus 和 MP3 输出均改变。只切换 LAME 时，MP3 输出均改变。其他格均为零。](../assets/grid-zh.svg)

切换 Opus 的 256 对里，MP3 输出每次都变，Speex 输出每次都没变。两条路径都用了 Opus 解码出来的声音。只看 Speex 的结果，很容易以为切换没发生。断点或调用标记能回答“谁在执行”，结果对照能回答“可见输出有没有变”。两种检查缺一不可。

### 函数调用的代价

Windows Theora 向 Linux Ogg 写数据时，小函数会被反复调用。一次 48 帧的计数运行记录了 553,544 次 `oggpackB_write`。同一个 Windows 编码器下，我们将通用 [libffi](https://github.com/libffi/libffi) 调用和按签名编译的入口放在一起测，另列两项对照。

| 48 帧编码任务 | 13 次运行的耗时中位数 |
| --- | ---: |
| Windows Theora → libffi → Linux Ogg | 229.104 ms |
| Windows Theora → 编译生成的入口 → Linux Ogg | 158.051 ms |
| Windows Theora → Windows Ogg | 157.237 ms |
| Linux Theora → Linux Ogg | 176.145 ms |

每轮打乱运行顺序。计时包括进程启动、装载和编码，解码校验另做。前两行的中位耗时相差 **31.01%**。三个 Windows 编码器配置的解码摘要相同，纯 Linux 配置的摘要不同。这项小测试支持为频繁调用的接口生成专用入口，无法说明 Windows 版本普遍更快。[全部计时样本](experiments/ffmpeg/timings.json)

## 十二个新任务，一个都没过

跑通一个目标后，再把同一个目标跑一遍，很难知道自己究竟消除了多少手工工作。最后一轮，我们先写好[十二项任务](experiments/admission/tasks.txt)，让纯 Linux 对照各跑两次。然后固定[扫描器、生成器、运行时和测试等 148 份文件](experiments/admission/frozen-files.sha256)，再从 Windows 包里选择 DLL。

选择器沿 Linux 程序实际使用的依赖查找导入符号，再与包里各个 DLL 的导出符号比对。它在包含九个 DLL 的 HDF5 包里找到了候选库，匹配了 189 个名字。可 `h5dump` 需要的一些入口在这个版本里已经找不到了。其中就包括 `H5Literate`。

| 阶段 | 首次结果 |
| --- | --- |
| 选出候选文件 | 12 个包全部选出 |
| 接口或依赖分析未通过 | 7 项 |
| 构建失败 | 1 项 |
| 启动、执行或结果校验失败 | 4 项 |
| **完整通过** | **0 / 12** |

[自动选择结果](experiments/admission/selection.json) · [扫描诊断](experiments/admission/scan.txt) · [首次运行](experiments/admission/first.json) · [独立目录重放节选](experiments/admission/replay.txt)

最容易漏掉的是 Pixman。Linux 的 `pdftocairo` 正常退出了，渲染出来的画面却不对。补上 MinGW 成对的初始化和退出处理后，再渲染 PDF 第一页，640 × 360 像素的 691,200 字节 RGB 数据才与 Linux 对照完全一致。换成只看退出码的测试，我们会把这个错误一直留在执行层里。

另外三个单项后来也通过了。YAJL 在没有传入回调表时可以继续，截断 JSON 仍须报错。GIF 读取走通了只读文件描述符到文件流的转换。Xvid 的 CPU 探测尝试安装信号处理函数，执行层拒绝改变宿主进程的信号处理，按 [C 运行库约定](https://learn.microsoft.com/en-us/cpp/c-runtime-library/reference/signal?view=msvc-170)返回错误，[组件的探测代码](https://github.com/arthenica/xvidcore/blob/master/xvidcore/src/xvid.c)可以自行回退。

这些都是改动后的单项复测。暂停时没有再用一份最终构建跑完全部任务。[各项状态和复测记录](experiments/README.zh-CN.md)保留了这一区别。

### 为什么不报一个总兼容率

前五批 50 个原始任务中，38 个曾在后续版本通过。各批的起点不同，而且我们有意挑了数据库、文档、媒体和依赖复杂的组件。其中有专写的测试客户端，有只有静态库的包，也有纯 Linux 对照就失败的程序。样本无法代表所有 DLL。

还有一个很容易美化数字的地方。Linux FFmpeg 要求 `x264_encoder_open_164`，最初选到的 Windows 构建是 165。换成 164 后编码成功，我们也把它用在了 19 个库的实验里。但 [165 的原始任务](experiments/admission/history.csv)仍记为失败，[164 的试验](experiments/ffmpeg/x264.json)单列。

## 已有工作和我停下来的地方

[Wine 和 Winelib](https://github.com/wine-mirror/wine)解决的范围远比这次实验广。[taviso/loadlibrary](https://github.com/taviso/loadlibrary)早已演示了 Linux 程序直接调用 Windows DLL。[yabridge](https://github.com/robbert-vdh/yabridge/blob/master/docs/architecture.md)则把 Windows 插件放进独立的 Wine 宿主，进程之间传递调用。如果插件可能崩溃，进程边界有实际价值。

这份记录能给后来者的具体参考，是如何保留现有 Linux 调用方，为不同依赖选择实现，以及如何抓住“看似成功”的错误。**在同一进程里执行受信任的库已经可行。拿到任意 DLL 就能放心接入，证据还远远不够。**

我们没有实现通用的 Windows 系统环境，也没有解决任意 C++ 对象和异常跨边界的问题。DLL 与宿主共享地址空间。只读授权限制的是执行层提供的文件接口，无法把不受信任的机器码关在沙箱里。

如果以后重启这项研究，我会先找能描述指针寿命、回调所有权和版本约束的可靠接口资料。然后拿一批从没看过的组件，提前写好验收条件，锁定运行时，再统计第一次就能完成任务的数量。我最想看到的进步，是下一批组件进来时，我们可以少写多少条专用规则。

[核验这些数字](experiments/README.zh-CN.md) · [回到项目首页](../README.zh-CN.md) · [English edition](README.md)

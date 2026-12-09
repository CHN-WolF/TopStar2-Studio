**中文** | [English](ARCHITECTURE_EN.md) · [← 返回首页 README](README.md)

# TopStar2 Studio 技术架构与实现说明

本文面向开发者与维护者，梳理 **TopStar2 Studio** 的全离线启动引导、`.pak` / Unity 4.6 AssetBundle 二进制编解码、应用内零延迟文件与目录选择器桥接、双引擎音频试听、以及 `.qps ↔ .xml` 谱面加解密与蓝线几何还原管线。

---

## 1. 系统整体架构

```mermaid
flowchart TD
    BAT["TopStar2 Studio.bat / qps↔xml .bat"] --> ENS["ensure_python.bat (离线 Python + 程序/*.whl 检查安装)"]

    ENS -->|"主编辑工具"| MAIN["脚本/chart_tool.py (PAK/AssetBundle 引擎 + Style C WebUI)"]
    ENS -->|"QPS -> XML"| Q2X["脚本/qps_to_xml.py"]
    ENS -->|"XML -> QPS"| X2Q["脚本/xml_to_qps.py"]

    MAIN <-->|"PyWebView js_api + evaluate_js 事件"| UI["内嵌 Style C WebUI (单文件 HTML/CSS/JS + 同步首帧 i18n)"]
    UI <-->|"file_picker_open / resolve_file_picker"| PICKER["应用内文件/目录选择弹窗 (打开/保存/筛选/覆盖确认)"]
    PICKER -.->|"可选回退: 系统弹窗…"| NATDLG["PyWebView 原生弹窗回退 (_open_native_file_dialog)"]

    MAIN --> PAK["脚本/unpack_pak.py (AES-256-ECB + 425B ZipCrypto)"]
    PAK --> BUNDLE["脚本/extract_bundle.py (UnityWeb LZMA + Serialized v9)"]
    BUNDLE <-->|"重压缩"| LZMA["程序/lzma.exe"]

    MAIN -->|"音频试听"| AUDIO["Edge WebView2 原生 Audio"]
    AUDIO -.->|"特殊编码自动回退"| FFPLAY["程序/ffplay.exe (首次从 ffplay.zip 自动解压)"]

    Q2X --> DEC["脚本/decode_qps.py (AES-128-CTR + 纯 Python 回退)"]
    X2Q --> DEC
    Q2X --> BL["脚本/BlueLine/*.txt (39 种蓝线轨迹模板)"]
    X2Q --> BL
```

---

## 2. 全离线环境自检（`ensure_python.bat`）

- 根目录三个功能 `.bat` 均统一委托 `ensure_python.bat` 执行依赖检测：
  1. 检测本机 Python（优先 `py -3`），缺失时自动运行 `程序/python-3.15.2-amd64.exe`（其次 `3.14.10`）。
  2. 检查 `Crypto`（`pycryptodome`）与 `webview`（`pywebview`）可导入性；若缺失则执行 `pip install --no-index --find-links="程序"` 从本地离线轮子目录安装全套依赖（含 `pythonnet`、`clr_loader`、`cffi`、`bottle`、`proxy_tools`、`pycparser`、`typing_extensions`），**全程不访问公网**。
- `.gitattributes` 显式声明 `*.bat -text` 与 `*.cmd -text`，避免 Git 换行归一化破坏 GBK 批处理脚本。

---

## 3. TopStar2 曲包与 AssetBundle 二进制管线

### 3.1 `.pak` 加密外层（`脚本/unpack_pak.py`）
1. **外层 AES**：采用 `AES-256-ECB` + `PKCS7` 填充；32 字节密钥取自 `DongleHelper.GetExtract()` 前 32 字节。
2. **内层 ZipCrypto**：解密后为标准 SharpZipLib 传统 ZipCrypto ZIP（单条 deflate 压缩条目，内含 `.assetbundle`），使用从 Unity 4.6 运行时捕获的 425 字节原始密码序列（`ZIP_PW`）流式加解密。

### 3.2 Unity 4.6 UnityWeb AssetBundle（`脚本/extract_bundle.py` + `脚本/chart_tool.py`）
- **解包与对象表解析**：校验 `UnityWeb` 魔数与流式头，LZMA 解压后读取 Serialized Version 9（Unity `4.6.4p3`）文件头、TypeTree 与对象表（`parse_objects()`）。
- **主包与预览包双包联动**：
  - 打开 `<Song>.pak` 时自动检测同目录 `preview_<Song>.pak`（反之亦然），同时映射曲目元信息（Song ID / 歌名 / 歌手）、各难度谱面（`TextAsset`）、正式/预览音频（`AudioClip`）与封面贴图（`Texture2D`）。
  - 保存时仅当预览包相关元信息、封面或预览音频被修改（dirty 标记）时才重写 `preview_<Song>.pak`，最大限度保持原包字节稳定。
- **封面贴图安全防护**：读取非压缩 `Texture2D` 生成 PNG 预览，替换封面时严格校验非交错 24/32 位 PNG 且宽高与原贴图完全一致；对压缩格式贴图（如 `Astronomia`、`B_Day`）自动禁止替换以防损坏。
- **重打包压缩**：重新序列化修改后的对象块并调用 `程序/lzma.exe` 压缩回 UnityWeb 流，再封装 ZipCrypto ZIP + AES-256-ECB 写回 `.pak`（若输入原本是 `.assetbundle` 则直接写回 `.assetbundle`）。

---

## 4. 桌面端架构与关键平台防呆

### 4.1 应用内零延迟文件/目录选择器（Win10 240Hz/1000Hz 防护）
- **背景**：Windows 10 22H2 + 240Hz 显示器 + 1000Hz 高回报率鼠标环境下，系统原生 `IFileOpenDialog` / `IFileSaveDialog`（`explorerframe.dll`）拖动存在系统级卡顿。
- **统一事件桥接架构（`chart_tool.py`）**：
  - `Api._open_file_dialog()` 作为全部 8 处打开/保存调用点（打开曲包、解包目录、提取/替换谱面、提取/替换音频、提取/替换封面）的唯一统一入口，透明路由至 Style C 应用内弹窗，业务调用方无需感知差异。
  - 后端先通过 `_parse_file_types()` 解析过滤器，向 WebUI 派发 `file_picker_open` 事件，随后使用 `threading.Event` 挂起等待前端回传；用户在前端浏览目录（`browse_fs()` 耗时约 ~1 ms，支持快速访问、`TopStar2 曲库` 自动探测、驱动器列表、面包屑、路径输入与实时文件名筛选）并确认后，前端回调 `resolve_file_picker()` 唤醒等待线程返回路径。
  - 保存模式自动调用 `check_save_target()` 补齐选中扩展名，并在目标文件已存在时通过主界面的统一确认弹窗提示是否覆盖；若用户点击左下角 **`系统弹窗…`**，则无缝切换至 `_open_native_file_dialog()` 回退路径。
  - **窗口关闭防死锁**：`win_close()` 主动唤醒并取消任何挂起中的选择器 `threading.Event`，防止关窗时后台线程阻塞。

### 4.2 音频播放、首帧无闪烁与交互细节
- **双引擎音频**：优先在 Edge WebView2 中原生播放（低延迟、支持实时进度条拖拽与暂停状态下定位、`Space` 播放/暂停、`←` / `→` 快进退）；当遇到浏览器不支持的编码时自动切到 `程序/ffplay.exe`（若尚未解压则从 `程序/ffplay.zip` 自动静默解压，满足大文件不进 Git LFS 的规范）。
- **无闪烁首帧双语注入**：HTML 模板在注入 WebView2 前即同步灌入当前语言词典（`脚本/i18n.py`），彻底消除英文环境下启动瞬间的中文闪屏。
- **防误操作保护**：在关闭窗口、重新打开或拖入新曲包前检测未保存改动并弹出确认弹窗；所有快捷键提示与焦点环（`:focus-visible`）均完整适配浅色/深色双主题。

---

## 5. QPS ↔ XML 谱面转换管线

### 5.1 `.qps` 格式与加解密（`脚本/decode_qps.py`）
- 文件为 `|||` 分隔文本：第 `0..26` 段为谱面头，末段为 Hex 编码的 `AES-128-CTR` 密文（解密后为 11 列音符 CSV）。
- **动态密钥派生**：16 字节 AES 密钥的前 12 字节取自头部索引 `[1, 5, 9, 13, 17, 15, 11, 7, 3, 18, 19, 20]`，后 4 字节拼接固定盐值 `7B F6 01 A8`；CTR 初始计数器为大端 `00..01`。内置纯 Python AES-128 实现作为无 `pycryptodome` 时的兜底。

### 5.2 坐标换算与蓝线几何还原（`qps_to_xml.py` + `xml_to_qps.py` + `BlueLine/`）
- **画布比例校正**：DP_TOOL 编辑器画布为 `640×384`，但 `.qps` 中 `ty` 按宽度 `640` 归一化存储，转换时需乘以 `640 / 384` 恢复纵向坐标，并按屏幕顺时针坐标系（0° 向右、90° 向下）做旋转取反以对齐游戏 Unity 欧拉角。
- **蓝线形状库（39 种 `BlueLine/*.txt`）**：
  - `QPS → XML`：按蓝线名称加载对应点集并应用缩放与旋转展开为游戏路径节点。
  - `XML → QPS`：遍历 `BlueLine/` 中全部 39 种模板进行几何误差匹配（容差 `2.0 px`），命中则无损还原为原始蓝线模板名与变换参数，未命中则降级为起终点直线蓝线。

---

## 6. 源码模块索引

| 模块路径 | 职责说明 |
| :--- | :--- |
| [TopStar2 Studio.bat](../TopStar2%20Studio.bat) | 主桌面端启动入口（调用离线检查并传递拖放参数） |
| [ensure_python.bat](../ensure_python.bat) | 全离线 Python 与 `程序/*.whl` 依赖检测及自动安装脚本 |
| [qps谱面转xml铺面.bat](../qps%E8%B0%B1%E9%9D%A2%E8%BD%ACxml%E9%93%BA%E9%9D%A2.bat) | `.qps → .xml` 拖放批处理入口 |
| [xml铺面转qps谱面.bat](../xml%E9%93%BA%E9%9D%A2%E8%BD%ACqps%E8%B0%B1%E9%9D%A2.bat) | `.xml → .qps` 拖放批处理入口 |
| [脚本/chart_tool.py](../脚本/chart_tool.py) | 核心曲包/AssetBundle 读写引擎、内嵌 Style C WebUI、内置零延迟文件选择器与双引擎音频播放 |
| [脚本/unpack_pak.py](../脚本/unpack_pak.py) | TopStar2 `.pak` AES-256-ECB + 425 字节 ZipCrypto 加解密与批量解包 |
| [脚本/extract_bundle.py](../脚本/extract_bundle.py) | Unity 4.6 UnityWeb AssetBundle LZMA 解压与 Serialized v9 TypeTree 解析 |
| [脚本/decode_qps.py](../脚本/decode_qps.py) | DP_TOOL `.qps` 头部解析与 AES-128-CTR 加解密（含纯 Python AES 回退） |
| [脚本/qps_to_xml.py](../脚本/qps_to_xml.py) | `.qps` 转 TopStar2 `PatternFile` `.xml`（坐标校正与蓝线展开） |
| [脚本/xml_to_qps.py](../脚本/xml_to_qps.py) | TopStar2 `PatternFile` `.xml` 还原为 `.qps`（39 种蓝线模板几何匹配） |
| [脚本/i18n.py](../脚本/i18n.py) | 桌面端与 CLI 中英文双语翻译词典 |
| [脚本/BlueLine/](../脚本/BlueLine/) | 39 套 DP_TOOL 蓝线轨迹模板定义文件 |

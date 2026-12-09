**中文** | [English](README_EN.md) · [使用教程](使用教程.md) · [封面要求](封面要求.md) · [技术架构与实现说明](ARCHITECTURE.md)

# TopStar2 Studio (`TopStar2-Studio`)

![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.14%20%2F%203.15-3776AB?style=flat-square)
![UI](https://img.shields.io/badge/UI-PyWebView%20(WebView2)-1E88E5?style=flat-square)
![Game](https://img.shields.io/badge/Game-TopStar2%20PAK%20%2F%20QPS-9C27B0?style=flat-square)

**TopStar2 Studio** 是一套面向 Windows 平台的 `TopStar2` 歌曲包（`.pak` / `.assetbundle`）全功能可视化编辑与谱面互转工具，支持谱面、正式/预览音频、32 位 PNG 封面及歌曲元信息的查看、提取、替换与无损写回，并附带 `.qps ↔ .xml` 批量谱面转换脚本。

双击根目录的 [`TopStar2 Studio.bat`](../TopStar2%20Studio.bat) 即可一键完成**全离线依赖自检**并启动桌面端，也可直接将 `.pak` / `.assetbundle` 拖放到脚本图标或应用窗口中打开。

## 文档导航

| 文档 | 面向读者 | 内容概要 |
| :--- | :--- | :--- |
| [README.md](README.md)（本文） | 所有用户 | 项目总览、核心特性、目录结构、环境要求与快速上手 |
| [使用教程.md](使用教程.md) | 桌面端用户 | 离线安装自检、曲包编辑按钮说明、音频试听、谱面互转与故障排查 |
| [封面要求.md](封面要求.md) | 曲包/封面制作者 | 540×116 32 位 PNG 封面尺寸、六边形版式参照与压缩贴图限制说明 |
| [技术架构与实现说明](ARCHITECTURE.md) | 开发者 / 维护者 | 整体架构图、`.pak`/UnityWeb 编解码、内置零延迟文件选择器桥接、QPS 加密算法与源码索引 |
| [English Documentation](README_EN.md) | International Users | Complete English portal, user guide, cover specs, and architecture reference |

---

## 核心特性

- **曲包一站式无损编辑**：支持打开 `.pak` 或解包后的 `.assetbundle`，自动配对同目录 `preview_<歌曲名>.pak` 预览包，一键解包到 `upack/`，按需增量写回（未改动预览内容时不重写预览包）。
- **内置零延迟文件/目录选择器（专为 Win10 240Hz/1000Hz 优化）**：所有打开与保存操作（曲包、谱面、音频、封面、解包目录）默认弹出与主界面同风格的 Style C 应用内文件/目录选择框，支持快速访问（含自动检测 `TopStar2 曲库`）、磁盘驱动器、可编辑路径栏、面包屑导航、文件名即时筛选、扩展名筛选与覆盖确认，彻底绕过 Windows 10 高刷高回报率环境下原生弹窗拖动卡顿的问题，同时保留「系统弹窗…」回退入口。
- **谱面与歌曲信息管理**：清晰展示全部难度谱面（难度 / 谱面 / 星级 / BPM / 大小 / 状态），支持行内编辑歌曲 ID、歌名、歌手、谱面名、星级与 BPM，支持提取、替换、空槽新增与删除谱面，并提供键盘快捷键（`Ctrl+O` / `Ctrl+S` / `↑` / `↓` / `Delete`）与未保存更改防丢确认。
- **双引擎音频试听与替换**：支持正式音频与预览音频的播放、暂停/继续（`Space`）、进度条点击/拖拽定位与方向键快进退（`←` / `→`），优先使用 Edge WebView2 原生解码，遇特殊编码自动回退至内置 `ffplay.exe`（首次自动从 `程序/ffplay.zip` 解压）。
- **封面高清预览与替换**：主界面直接渲染高清封面，点击即可弹出 1:1 原尺寸预览窗，支持提取与严格尺寸校验替换 32 位透明 PNG 封面（根目录附带 `封面参照.png`）。
- **QPS ↔ XML 批量谱面互转**：拖放 `.qps` / `.xml` 文件或整个文件夹到对应 `.bat` 即可批量互转，完整还原 39 种 `BlueLine` 蓝线轨迹形状，无缝衔接 DP 谱面编辑器。
- **全离线开箱即用 & 现代双主题**：内置 Python 3.15/3.14 安装包与全套 `.whl` 离线依赖（`pycryptodome`、`pywebview`、`pythonnet` 等），**全程无需联网**；顶栏支持 **`中文 / EN`** 实时切换与 **暖调浅色 / 曜石深色** 双主题。

---

## 目录结构

```text
TopStar2 Studio/
├─ TopStar2 Studio.bat               # 主工具入口：自动离线装依赖并启动桌面端（支持拖放曲包）
├─ ensure_python.bat                 # 共享离线环境检查脚本（Python + 离线 .whl 轮子安装）
├─ qps谱面转xml铺面.bat               # 拖放批量转换工具：DP_TOOL .qps → TopStar2 .xml
├─ xml铺面转qps谱面.bat               # 拖放批量反向工具：TopStar2 .xml → DP_TOOL .qps
├─ 封面参照.png                       # 540×116 原版歌曲封面版式参考图（1234）
├─ .gitattributes                    # 强制 *.bat / *.cmd 保持 CRLF 原始字节，避免 Git 换行破坏
├─ .gitignore                        # 忽略缓存、临时解压产物与本地界面配置
├─ docs/                             # 中英文双语文档门户（仓库根目录不放 .md）
│  ├─ README.md                      # 中文项目首页（GitHub 默认展示）
│  ├─ README_EN.md                   # English README
│  ├─ 使用教程.md                     # 中文详细使用教程
│  ├─ USER_GUIDE.md                  # English User Guide
│  ├─ 封面要求.md                     # 中文封面尺寸与格式规格
│  ├─ COVER_REQUIREMENTS.md          # English Cover Requirements
│  ├─ ARCHITECTURE.md                # 中文技术架构与实现说明
│  └─ ARCHITECTURE_EN.md             # English Architecture & Implementation
├─ 程序/                              # 全离线运行环境与辅助二进制（无需联网）
│  ├─ python-3.15.2-amd64.exe        # 内置 Python 3.15 安装包（优先）
│  ├─ python-3.14.10-amd64.exe       # 内置 Python 3.14 安装包（备用）
│  ├─ pywebview / pythonnet / pycryptodome 等全套离线 .whl
│  ├─ lzma.exe                       # UnityWeb AssetBundle LZMA 压缩工具
│  ├─ ffplay.zip                     # 备用音频播放器压缩包（首次回退自动解压 ffplay.exe）
│  └─ ffplay-LICENSE.txt             # FFmpeg / ffplay 许可声明
└─ 脚本/                              # Python 后端、内嵌 WebUI 与谱面转换源码
   ├─ chart_tool.py                  # 主程序：PAK/AssetBundle 读写引擎 + Style C WebUI + 内置文件选择器
   ├─ unpack_pak.py                  # TopStar2 .pak AES-256-ECB + 425 字节密钥 ZipCrypto 编解码
   ├─ extract_bundle.py              # Unity 4.6 UnityWeb AssetBundle LZMA 解压与序列化解析
   ├─ decode_qps.py                  # DP_TOOL .qps 头部解析与 AES-128-CTR 解密器
   ├─ qps_to_xml.py                  # .qps → TopStar2 PatternFile .xml 转换器
   ├─ xml_to_qps.py                  # TopStar2 PatternFile .xml → .qps 还原器（含蓝线形状匹配）
   ├─ i18n.py                        # 全局中英文双语词典
   └─ BlueLine/                      # 39 种 DP_TOOL 蓝线轨迹模板定义（*.txt）
```

---

## 环境要求

| 组件 | 要求说明 |
| :--- | :--- |
| **操作系统** | Windows 10 / Windows 11（64 位，系统自带 Microsoft Edge WebView2 运行时） |
| **Python** | Python 3.14 或 3.15（未安装时由 `ensure_python.bat` 自动从 `程序/` 安装） |
| **Python 依赖** | `pycryptodome`、`pywebview`、`pythonnet`、`clr_loader`、`cffi`、`bottle` 等均以 `.whl` 打包在 `程序/`，**100% 离线自动安装** |
| **音频回退** | 优先 WebView2 原生解码；自动回退 `程序/ffplay.zip` 内置的 `ffplay.exe` |

---

## 快速开始

### 1. 编辑 TopStar2 歌曲包（桌面端）
1. 保持整个 `TopStar2 Studio` 目录完整，双击 **`TopStar2 Studio.bat`**（首次启动会自动离线检查并补齐 Python 与全部依赖）。
2. 点击 **「打开 pak / assetbundle」**（`Ctrl+O`），在内置零延迟文件选择器中挑选歌曲主包（也可直接把 `<歌曲名>.pak` 拖入窗口或拖到 `.bat` 图标上）。
3. 确保预览包 `preview_<歌曲名>.pak` 与主包位于同一目录，工具会自动配对载入封面、歌名、歌手、星级与预览音频。
4. 按需编辑元信息、试听/替换音频、替换/提取/删除各难度谱面或替换 32 位 PNG 封面，最后按 **`Ctrl+S`**（或点击右下角 **「保存」**）写回原格式。
5. 将 `<歌曲名>.pak` 与 `preview_<歌曲名>.pak` 放入游戏目录 `TopStar2\Music\<歌曲名>\` 并重启游戏生效。

### 2. QPS ↔ XML 批量谱面转换
- **QPS → XML**：将一个或多个 `.qps` 文件（或整个文件夹）直接拖放到 **`qps谱面转xml铺面.bat`** 上，会在原文件旁生成同名 `.xml`。
- **XML → QPS**：将一个或多个 `.xml` 谱面（或整个文件夹）直接拖放到 **`xml铺面转qps谱面.bat`** 上，会在原文件旁生成同名 `.qps`。

---

## 使用提示与常见问题

- **改了「歌名 / 歌手」但选歌界面文字没变**：游戏选歌列表上显示的文字画在封面图片中，修改文本框不会更改封面图；如需修改显示效果，请按 [封面要求.md](封面要求.md) 制作对应尺寸的 32 位透明 PNG 并使用「替换封面」。
- **部分歌曲封面无法替换**：`Astronomia` 与 `B_Day` 的封面采用压缩贴图格式，工具会自动拦截替换以防止曲包损坏。
- **需要使用原生 Windows 文件弹窗**：在内置文件/目录选择框左下角点击 **`系统弹窗…`** 即可按需切换回 Windows 原生弹窗。
- **装完 Python 后命令行提示找不到 `py`**：安装完成后请**新开一个命令提示符窗口**刷新环境变量；更多排查步骤见 [使用教程.md](使用教程.md)。

---

## 命令行 / 快捷用法

在仓库根目录也可以直接通过命令行调用启动脚本或底层批处理脚本：

```bat
:: 启动桌面编辑界面，或直接打开指定曲包
TopStar2 Studio.bat
TopStar2 Studio.bat "F:\SteamLibrary\steamapps\common\TopStar2\Music\1234\1234.pak"

:: 批量转换 QPS 谱面为 XML / 反向还原为 QPS
qps谱面转xml铺面.bat "D:\charts\song_normal.qps"
xml铺面转qps谱面.bat "D:\charts\song_normal.xml"

:: 批量解包整个 TopStar2 Music 目录下的所有 .pak
py -3 脚本\unpack_pak.py --batch "F:\SteamLibrary\steamapps\common\TopStar2\Music"

:: 验证离线依赖是否安装就绪
py -3 -c "import Crypto, webview; print('ok')"
```

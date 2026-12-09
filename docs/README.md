**中文** | [English](README_EN.md) · [使用教程](使用教程.md)

# TopStar2 Studio (`TopStar2-Studio`)

![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.14%20%2F%203.15-3776AB?style=flat-square)
![UI](https://img.shields.io/badge/UI-PyWebView%20(WebView2)-1E88E5?style=flat-square)
![Game](https://img.shields.io/badge/Game-TopStar2%20PAK%20%2F%20QPS-9C27B0?style=flat-square)

**TopStar2 Studio** 是一套面向 Windows 平台的 `TopStar2` 歌曲包（`.pak` / `.assetbundle`）可视化编辑与谱面互转工具，支持谱面、正式/预览音频、32 位 PNG 封面与歌曲元信息的查看、提取、替换及无损写回，并附带 `.qps ↔ .xml` 批量谱面转换脚本。

双击根目录的 [`TopStar2 Studio.bat`](../TopStar2%20Studio.bat) 即可完成**全离线依赖自检**并启动桌面端，也支持将 `.pak` / `.assetbundle` 直接拖放到脚本图标或应用窗口中打开。

## 文档导航

| 文档 | 面向读者 | 内容概要 |
| :--- | :--- | :--- |
| [README.md](README.md)（本文） | 所有用户 | 项目概览、核心特性、环境要求、3 步快速开始、目录结构与命令速查 |
| [使用教程.md](使用教程.md) | 桌面端用户 | 离线初始化、界面按钮与快捷键、封面制作规格、QPS↔XML 转换及全部排错 |
| [English Documentation](README_EN.md) | International Users | English portal README and complete User Guide |

---

## 核心特性

- **曲包一站式无损编辑**：打开 `.pak` 或 `.assetbundle` 自动配对同目录 `preview_<歌曲名>.pak`，支持一键解包到 `upack/` 与按需增量写回。
- **零延迟内置文件/目录选择器**：所有打开、保存与解包目录操作默认使用 Style C 应用内弹窗（支持 `TopStar2 曲库` 自动识别、快速访问、面包屑、实时筛选与覆盖确认），彻底绕过 Windows 10 高刷高回报率鼠标下原生弹窗拖动卡顿，同时保留 `系统弹窗…` 回退入口。
- **谱面与元信息管理**：支持行内编辑歌曲 ID、歌名、歌手、谱面名、星级与 BPM，支持提取、替换、空槽新增与删除谱面，内置快捷键与未保存改动防丢确认。
- **双引擎音频试听与替换**：支持正式/预览音频播放、进度条拖拽定位与键盘快进退，优先 Edge WebView2 原生解码，遇特殊编码自动回退至内置 `ffplay.exe`。
- **封面高清预览与严格校验**：主界面清晰展示封面并支持点击弹出 1:1 原尺寸预览，替换 32 位透明 PNG 时严格校验尺寸并拦截压缩贴图防损坏。
- **QPS ↔ XML 批量互转 & 100% 离线打包**：拖放即可批量互转谱面并还原 39 种 `BlueLine` 蓝线轨迹；内置 Python 安装包与全套 `.whl` 依赖，全程无需联网。

---

## 环境要求

| 组件 | 要求说明 |
| :--- | :--- |
| **操作系统** | Windows 10 / Windows 11（64 位，系统自带 Edge WebView2 运行时） |
| **Python** | Python 3.14 或 3.15（缺失时由 `ensure_python.bat` 自动从 `程序/` 安装） |
| **Python 依赖** | `pycryptodome`、`pywebview`、`pythonnet`、`cffi`、`bottle` 等均已打包在 `程序/`，**100% 离线安装** |
| **音频回退** | 优先 WebView2 原生解码；自动按需从 `程序/ffplay.zip` 解压 `ffplay.exe` |

---

## 快速开始

1. 保持整个 `TopStar2 Studio` 目录完整，双击 **`TopStar2 Studio.bat`**（首次启动自动离线补齐环境）。
2. 点击 **「打开 pak / assetbundle」**（`Ctrl+O`）或直接将 `<歌曲名>.pak` 拖入窗口编辑，完成后按 **`Ctrl+S`** 保存。
3. 将 `<歌曲名>.pak` 与 `preview_<歌曲名>.pak` 放回 `TopStar2\Music\<歌曲名>\` 并重启游戏生效。

> 详细的界面按钮说明、32 位 PNG 封面制作规格、QPS ↔ XML 谱面批处理及常见问题排查，请阅读 **[使用教程.md](使用教程.md)**。

---

## 目录结构

```text
TopStar2 Studio/
├─ TopStar2 Studio.bat               # 主工具入口：离线环境自检 + 启动桌面端（支持拖放曲包）
├─ ensure_python.bat                 # 共享离线环境引导脚本（Python + 程序/*.whl）
├─ qps谱面转xml铺面.bat               # 拖放批量转换：DP_TOOL .qps → TopStar2 .xml
├─ xml铺面转qps谱面.bat               # 拖放批量还原：TopStar2 .xml → DP_TOOL .qps
├─ 封面参照.png                       # 540×116 原版歌曲封面版式参考图（1234）
├─ .gitattributes                    # 强制 *.bat / *.cmd 保持 CRLF 原始字节
├─ .gitignore                        # 忽略缓存、临时解压产物与本地配置
├─ docs/                             # 中英文双语文档（仓库根目录不放 .md）
│  ├─ README.md                      # 中文项目首页
│  ├─ README_EN.md                   # English README
│  ├─ 使用教程.md                     # 中文详细使用教程、封面规格与排错
│  └─ USER_GUIDE.md                  # English User Guide, Cover Specs & Troubleshooting
├─ 程序/                              # 离线 Python 安装包、全套 .whl、lzma.exe 与 ffplay.zip
└─ 脚本/                              # chart_tool.py 主程序、PAK/Bundle/QPS 编解码脚本与 BlueLine/ 模板库
```

---

## 命令行 / 快捷用法

```bat
:: 启动桌面端，或直接打开指定曲包
TopStar2 Studio.bat
TopStar2 Studio.bat "F:\SteamLibrary\steamapps\common\TopStar2\Music\1234\1234.pak"

:: 批量转换 QPS ↔ XML 谱面
qps谱面转xml铺面.bat "D:\charts\song_normal.qps"
xml铺面转qps谱面.bat "D:\charts\song_normal.xml"

:: 批量解包整个 TopStar2 Music 目录
py -3 脚本\unpack_pak.py --batch "F:\SteamLibrary\steamapps\common\TopStar2\Music"

:: 验证离线依赖状态
py -3 -c "import Crypto, webview; print('ok')"
```

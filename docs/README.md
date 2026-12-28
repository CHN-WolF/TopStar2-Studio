**中文** | [English](README_EN.md) · [使用教程](使用教程.md)

# TopStar2 Studio (`TopStar2-Studio`)

![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.14%20%2F%203.15-3776AB?style=flat-square)
![UI](https://img.shields.io/badge/UI-PyWebView%20(WebView2)-1E88E5?style=flat-square)
![Game](https://img.shields.io/badge/Game-TopStar2%20PAK%20%2F%20QPS-9C27B0?style=flat-square)

面向 **Windows 平台 TopStar2 玩家与谱面作者** 的歌曲包（`.pak` / `.assetbundle`）可视化编辑与谱面互转桌面工具。双击根目录的 <a href="../TopStar2%20Studio.bat"><code>TopStar2 Studio.bat</code></a> 即可完成全离线环境自检并无黑框启动图形界面，也支持将曲包拖放到启动脚本或应用窗口中直接打开。

---

## 解决什么痛点

| 角色/场景 | 常见痛点 | 本工具如何解决 |
| :--- | :--- | :--- |
| **谱面作者** | 手动解包、修改、重打包 `.pak` 与 `.assetbundle` 流程繁琐，容易漏改 `preview_<歌曲名>.pak` 或写坏加密封装 | **一站式无损编辑与主副包联动**：打开主包自动配对同目录预览包，按需增量写回，仅在预览数据变动时才重写预览包 |
| **DP 谱面迁移** | `DP_TOOL` 的 `.qps` 谱面与 TopStar2 `.xml` 格式不互通，蓝线轨迹手动重绘耗时易错 | **QPS ↔ XML 批量互转**：拖放文件或文件夹即可批量互转，并自动匹配还原 39 种 `BlueLine` 蓝线模板轨迹 |
| **封面与音频替换** | 封面尺寸不符或误替换压缩贴图会导致游戏加载异常；部分曲包音频无法直接试听核对 | **封面严格校验 + 双引擎试听**：替换 32 位透明 PNG 前校验像素尺寸并拦截压缩贴图；优先 Edge WebView2 原生播放，遇特殊编码自动回退内置 `ffplay.exe` |
| **Windows 10 高刷用户** | 在高刷新率显示器与高回报率鼠标环境下，系统原生文件选择弹窗容易出现拖动卡顿 | **零延迟内置文件/目录选择器**：所有打开、保存与解包目录默认使用应用内选择器（自动识别 `TopStar2 曲库`），同时保留 `系统弹窗…` 回退入口 |
| **离线环境部署** | 缺少 Python 或网络受限时，配置加密与界面依赖容易失败 | **100% 离线打包自检**：内置 Python 3.14 / 3.15 安装包与全套 `.whl` 依赖轮子，首次启动自动完成离线安装 |

---

## 核心功能

### 曲包编辑：谱面、音频与元信息无损写回
- **主副包自动配对与增量保存**：打开 `.pak` 或 `.assetbundle` 自动关联同目录 `preview_<歌曲名>.pak`，支持一键解包到 `upack/`，写回时严格保持原格式且未改动预览数据时不重写预览包。
- **谱面槽位与元信息行内管理**：支持编辑歌曲 ID、歌名、歌手及选中难度的谱面名、星级与 BPM；可提取、替换、向空槽新增或删除谱面，内置键盘快捷键与未保存改动防丢确认。
- **双引擎音频试听与替换**：支持正式音频与预览音频播放、进度条拖拽定位与方向键快进退，支持提取或替换 Ogg / Wav 音轨；WebView2 无法解码时自动回退至内置 `ffplay.exe`。

### 封面管理与谱面互转：高清校验与 QPS ↔ XML 批处理
- **封面 1:1 预览与防损坏校验**：主界面点击封面即可弹出 1:1 原尺寸灯箱预览；替换 24/32 位非交错 PNG 时严格校验宽高一致，并自动拦截压缩贴图封面防止曲包损坏。
- **QPS ↔ XML 拖放批处理**：将 `.qps` 或 `.xml` 文件（或整个目录）拖放到对应批处理脚本即可批量互转，XML 转 QPS 时自动匹配还原 39 种 `BlueLine` 模板形状。

### 桌面体验与离线封装：零延迟选择器与免联网部署
- **零延迟内置文件/目录选择器**：支持快捷位置、自动识别 `TopStar2 曲库`、面包屑导航、路径直达、文件名实时筛选与覆盖确认，并保留 `系统弹窗…` 一键切换入口。
- **开箱即用双语双主题**：通过 `pythonw.exe` 无黑框启动，顶栏支持 `中文 / EN` 与浅色/深色主题实时切换并自动持久化；依赖与离线包全部收纳在 `程序/`，无需联网即可运行。

---

## 环境要求

| 组件 | 要求说明 |
| :--- | :--- |
| **操作系统** | Windows 10 / Windows 11（64 位，系统自带 Edge WebView2 运行时） |
| **Python** | Python 3.14 或 3.15（缺失时由 `ensure_python.bat` 自动从 `程序/` 离线安装） |
| **Python 依赖** | `pycryptodome`、`pywebview`、`pythonnet`、`cffi`、`bottle` 等均已打包在 `程序/`，**100% 离线安装** |
| **音频回退** | 优先 Edge WebView2 原生解码；按需自动从 `程序/ffplay.zip` 解压 `ffplay.exe` |

---

## 快速开始

1. 保持整个 `TopStar2 Studio` 目录完整，双击根目录的 <a href="../TopStar2%20Studio.bat"><code>TopStar2 Studio.bat</code></a>（首次启动自动离线补齐运行环境）。
2. 点击 **「打开 pak / assetbundle」**（`Ctrl+O`）或直接将 `<歌曲名>.pak` 拖入窗口编辑谱面、音频、封面与元信息，完成后按 **`Ctrl+S`** 保存。
3. 将 `<歌曲名>.pak` 与 `preview_<歌曲名>.pak` 放回 `TopStar2\Music\<歌曲名>\` 目录并完全重启游戏生效。

> 详细的界面按钮与快捷键说明、32 位 PNG 封面制作规格、QPS ↔ XML 批处理流程及故障排查，请查看 **[使用教程](使用教程.md)**。

---

## 目录结构

```text
TopStar2 Studio/
├─ TopStar2 Studio.bat               # 主工具入口：离线环境自检 + 静默启动桌面端（支持拖放曲包）
├─ ensure_python.bat                 # 共享离线环境引导脚本（自动安装 Python + 程序/*.whl）
├─ qps谱面转xml铺面.bat               # 拖放批量转换：DP_TOOL .qps → TopStar2 .xml
├─ xml铺面转qps谱面.bat               # 拖放批量还原：TopStar2 .xml → DP_TOOL .qps
├─ 封面参照.png                       # 540×116 原版歌曲封面版式参考图（1234）
├─ .gitattributes                    # 强制 *.bat / *.cmd 保持 CRLF 原始字节
├─ .gitignore                        # 忽略缓存、临时解压产物与本地配置
├─ docs/                             # 中英文双语文档（仓库根目录不放 .md）
│  ├─ README.md                      # 中文项目首页（GitHub 仓库主页自动渲染）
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

:: 批量转换 QPS ↔ XML 谱面（支持单个文件、多个文件或整个文件夹）
qps谱面转xml铺面.bat "D:\charts\song_normal.qps"
xml铺面转qps谱面.bat "D:\charts\song_normal.xml"

:: 批量解包整个 TopStar2 Music 目录到各歌曲文件夹下的 upack/
py -3 脚本\unpack_pak.py --batch "F:\SteamLibrary\steamapps\common\TopStar2\Music"

:: 验证离线依赖是否就绪
py -3 -c "import Crypto, webview; print('ok')"
```

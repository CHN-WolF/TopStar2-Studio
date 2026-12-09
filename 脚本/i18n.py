"""UI language. Chinese Windows stays Chinese. Every other display language uses English."""

from __future__ import annotations

import ctypes
import locale

_EN = {
    "TopStar2 Studio": "TopStar2 Studio",
    "TopStar2曲包工具": "TopStar2 Studio",
    "TopStar2 曲包工具": "TopStar2 Studio",
    "打开 pak / assetbundle": "Open PAK / AssetBundle",
    "解包 pak": "Unpack PAK",
    "提取谱面": "Extract Chart",
    "提取铺面": "Extract Chart",
    "提取正式音频": "Extract Full Audio",
    "提取预览音频": "Extract Preview Audio",
    "提取封面": "Extract Cover",
    "把 pak 拖进窗口，或点上方按钮打开": "Drop a .pak or .assetbundle file here, or click Open above",
    "把 pak 拖进窗口，或点左边按钮打开": "Drop a .pak or .assetbundle file here, or click to browse",
    "拖拽曲包到窗口可随时切换": "Drop a pack anywhere to switch",
    "点击查看大图": "Click to inspect 1:1 cover",
    "封面预览": "Cover Preview",
    "释放以打开曲包文件": "Release to open pack file",
    "支持 .pak 与 .assetbundle 格式": "Supports .pak and .assetbundle files",
    "未加载曲包": "No Pack Loaded",
    "未保存": "Unsaved",
    "歌曲 ID": "Song ID",
    "歌名": "Title",
    "歌手": "Artist",
    "输入歌曲 ID": "Enter Song ID",
    "输入歌名": "Enter title",
    "输入歌手": "Enter artist",
    "应用歌曲信息": "Apply Song Info",
    "播放正式音频": "Play Audio",
    "播放预览音频": "Play Preview",
    "暂停播放": "Pause",
    "继续播放": "Resume",
    "停止播放": "Stop",
    "正在播放正式音频": "Playing Full Audio",
    "正在播放预览音频": "Playing Preview",
    "已暂停正式音频": "Full Audio Paused",
    "已暂停预览音频": "Preview Paused",
    "难度": "Difficulty",
    "谱面": "Chart",
    "铺面": "Chart",
    "星级": "Level",
    "大小": "Size",
    "状态": "Status",
    "正常": "Normal",
    "已替换": "Replaced",
    "已添加": "Added",
    "已删除": "Deleted",
    "无谱面": "Empty",
    "替换选中的谱面": "Replace Selected Chart",
    "删除选中的谱面": "Delete Selected Chart",
    "替换正式音频": "Replace Full Audio",
    "替换预览音频": "Replace Preview Audio",
    "替换封面": "Replace Cover",
    "保存": "Save",
    "保存中…": "Saving…",
    "解包中…": "Unpacking…",
    "加载中…": "Loading…",
    "保存 assetbundle": "Save AssetBundle",
    "保存 pak": "Save PAK",
    "打不开": "Can't Open",
    "请把 pak 或 assetbundle 拖进来。": "Please drop a .pak or .assetbundle file.",
    "还没有打开": "No File Open",
    "先打开要解包的 pak。": "Open a .pak file before unpacking.",
    "先打开 pak。": "Open a .pak file first.",
    "不用解包": "Already Unpacked",
    "当前打开的已经是 assetbundle。": "The opened file is already an .assetbundle.",
    "没有解出来": "Nothing Unpacked",
    "没有写出 assetbundle。": "No .assetbundle file was written.",
    "解包完成": "Unpack Complete",
    "有的包没解开": "Some Packs Failed",
    "打开歌曲": "Open Song Pack",
    "全部": "All Files",
    "正式音频 {size}": "Full Audio {size}",
    "预览音频 {size}": "Preview Audio {size}",
    "{size} MB": "{size} MB",
    "{size} KB": "{size} KB",
    "{size} 字节": "{size} B",
    "封面 {size}": "Cover {size}",
    "来源 {name}": "Source: {name}",
    "难度 {n}": "Difficulty {n}",
    "名字": "Name",
    "按 Enter 应用修改": "Press Enter to apply",
    "替换 {name}": "Replace {name}",
    "不是 XML": "Not an XML Chart",
    "这个文件看起来不是谱面 XML，仍然替换吗？": "This file does not look like chart XML. Replace it anyway?",
    "仍然替换": "Replace Anyway",
    "替换失败": "Replace Failed",
    "替换成功": "Replaced Successfully",
    "谱面已替换": "Chart replaced",
    "谱面已添加": "Chart added",
    "音频已替换": "Audio replaced",
    "封面已替换": "Cover replaced",
    "歌曲信息已应用": "Song info applied",
    "没有选中": "Nothing Selected",
    "先在列表里选中一个难度。": "Select a difficulty row in the list first.",
    "尚未打开曲包": "No Song Pack Open",
    "将 .pak 或 .assetbundle 拖放到窗口任意位置，或点击上方打开按钮": "Drop a .pak or .assetbundle anywhere in the window, or click Open above",
    "没有谱面": "No Chart",
    "没有铺面": "No Chart",
    "这个难度是空的，没有可以提取的谱面。": "This difficulty slot is empty, so there is no chart to extract.",
    "这个难度是空的，没有可以提取的铺面。": "This difficulty slot is empty, so there is no chart to extract.",
    "提取失败": "Extract Failed",
    "已提取": "Extracted",
    "没有音频": "No Audio",
    "这个包里没有这段音频。": "This pack does not contain that audio track.",
    "不能提取": "Can't Extract",
    "这段音频不是 Ogg 或 Wav。": "This audio is not in Ogg or Wav format.",
    "_预览": "_preview",
    "音频": "Audio",
    "这个难度是空的，没有可以删的谱面。": "This difficulty slot is empty, so there is no chart to delete.",
    "这首谱面": "this chart",
    "删除谱面": "Delete Chart",
    "删除 {name}？这个难度的选歌列表里不会再出现这首歌。": "Delete {name}? This song will no longer appear in the song list for this difficulty.",
    "确认删除": "Delete",
    "确认": "Confirm",
    "取消": "Cancel",
    "删除失败": "Delete Failed",
    "谱面已删除": "Chart deleted",
    "不能播放": "Can't Play",
    "程序目录里没有 ffplay，没法预览音频。": "ffplay is missing from the program folder, so audio cannot be played.",
    "没有写上": "Not Applied",
    "星级和 BPM 要填整数": "Level and BPM must be whole numbers.",
    "_封面.png": "_cover.png",
    "选择封面 PNG": "Choose a Cover PNG",
    "选择音频": "Choose Audio File",
    "不是音频": "Not an Audio File",
    "请选择 Ogg 或 Wav 文件。": "Please choose an Ogg or Wav file.",
    "已保存": "Saved Successfully",
    "保存失败": "Save Failed",
    "曲包已加载": "Pack Loaded",
    "切换到浅色模式": "Switch to Light Theme",
    "切换到深色模式": "Switch to Dark Theme",
    "最小化": "Minimize",
    "最大化": "Maximize",
    "还原窗口": "Restore",
    "关闭": "Close",
    "没有这个难度": "That difficulty does not exist",
    "这个难度已经有谱面": "This difficulty already has a chart",
    "这个难度没有谱面": "This difficulty has no chart",
    "已经有同名谱面": "A chart with that name already exists",
    "谱面不在包里": "The chart is not in the pack",
    "不是 UnityWeb assetbundle": "This is not a UnityWeb assetbundle",
    "缺少 lzma.exe，不能打出游戏能读的包": "lzma.exe is missing, so a pack the game can read cannot be written",
    "lzma 压缩失败": "LZMA compression failed",
    "星级从 1 开始": "Level starts at 1",
    "音频对象里没有 Ogg 或 Wav 数据": "The audio object has no Ogg or Wav data",
    "封面对象太短": "The cover object is too short",
    "封面尺寸无效": "The cover size is invalid",
    "封面里没有像素数据": "The cover has no pixel data",
    "请选择 PNG 图片": "Please choose a PNG image",
    "这张 PNG 不完整": "This PNG is incomplete",
    "请使用 24 位或 32 位、不交错的 PNG": "Please use a non-interlaced 24-bit or 32-bit PNG",
    "这张 PNG 的像素不完整": "This PNG's pixels are incomplete",
    "这张 PNG 的扫描行无法读取": "This PNG's scanlines cannot be read",
    "封面像素数量不对": "The cover has the wrong number of pixels",
    "这张封面是压缩格式（{width}×{height}），只能替换 32 位未压缩封面": "This cover is compressed ({width}×{height}). Only an uncompressed 32-bit cover can be replaced",
    "封面必须是 {width}×{height} 的 PNG，这张是 {got_width}×{got_height}": "The cover must be a {width}×{height} PNG (got {got_width}×{got_height})",
    "谱面里没有 bpm 属性": "The chart has no bpm attribute",
    "这是预览包，旁边没有正式曲 pak / assetbundle": "This is a preview pack, and the main song pak / assetbundle is not beside it",
    "这个难度不是空的": "This difficulty is not empty",
    "谱面名字不能为空，也不能包含路径": "The chart name cannot be empty or contain a path",
    "已经有叫 {name} 的文件": "A file named {name} already exists",
    "没有这个谱面": "That chart does not exist",
    "谱面名字重复": "Chart names must be unique",
    "旁边没有 preview pak，不能替换预览音频": "No preview pak beside it, so preview audio cannot be replaced",
    "旁边没有预览包，封面在 preview 里": "No preview pack beside it. The cover is stored in the preview pack",
    "预览包里没有封面": "The preview pack has no cover",
    "旁边没有预览包，歌曲信息写在 preview 里": "No preview pack beside it. Song info is stored in the preview pack",
    "{name} 里没有 .assetbundle": "{name} has no .assetbundle",
    "放弃未保存的修改？": "Discard Unsaved Changes?",
    "当前曲包还有未保存的修改，继续操作将丢失这些更改。": "This song pack has unsaved changes. Continuing will discard them.",
    "放弃并继续": "Discard & Continue",
    "打开 pak / assetbundle (Ctrl+O)": "Open PAK / AssetBundle (Ctrl+O)",
    "保存修改 (Ctrl+S)": "Save Changes (Ctrl+S)",
    "播放或暂停正式音频 (Space)": "Play or Pause Full Audio (Space)",
    "暂停 / 继续播放 (Space)": "Pause / Resume Playback (Space)",
    "删除选中的谱面 (Delete)": "Delete Selected Chart (Delete)",
    "音频播放进度 (左右方向键快进/快退)": "Audio playback progress (Left / Right arrows to seek)",
}


def _display_language_is_chinese():
    """Windows display language, not the regional number format."""
    try:
        lang_id = int(ctypes.windll.kernel32.GetUserDefaultUILanguage())
    except Exception:
        lang_id = 0
    if lang_id:
        return (lang_id & 0x3FF) == 0x04
    for name in (locale.getlocale()[0],):
        if name and name.lower().replace("-", "_").startswith("zh"):
            return True
    return False


chinese = _display_language_is_chinese()


def set_chinese(value):
    global chinese
    chinese = bool(value)


def get_translations(lang: str | None = None) -> dict[str, str]:
    """Return full key->value dictionary for the requested language ('zh' or 'en')."""
    use_zh = chinese if lang is None else (lang == "zh")
    if use_zh:
        return {k: k for k in _EN}
    return dict(_EN)


def t(text, **kwargs):
    if not chinese:
        text = _EN.get(text, text)
    if kwargs:
        return text.format(**kwargs)
    return text

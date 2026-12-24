# Albion 简体中文汉化

1995 年 Blue Byte 角色扮演游戏《阿尔比恩》（Albion）GOG 版的简体中文汉化，正在制作，还没有可安装的版本。

## 做法

- 游戏数据来自玩家自己的 GOG 版光盘映像 `game.gog`，仓库不含原版文件和完整英文文本。
- 文本由 `tools/extract.py` 读出，译名统一取自 [`locales/zh-CN/glossary.tsv`](locales/zh-CN/glossary.tsv) 和 [`locales/zh-CN/keywords.tsv`](locales/zh-CN/keywords.tsv)，写法见 [`locales/zh-CN/STYLE.md`](locales/zh-CN/STYLE.md)。
- 程序基于 [M-HT/SR](https://github.com/M-HT/SR) 的 x86 静态重编译版本，增加双字节文字和高分辨率字形显示。

## 进度

| 部分 | 状态 |
| --- | --- |
| 文本提取 | 完成 |
| 名词表、关键词表 | 初稿完成 |
| 剧情与界面翻译 | 未开始 |
| 中文字体与显示 | 未开始 |
| 图片文字 | 未开始 |

## 提取与检查

```
python tools/extract.py --game "C:\Program Files\GOG Galaxy\Games\Albion"
python tools/check_glossary.py --libs original/cd/XLDLIBS
```

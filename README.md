# Albion 简体中文汉化

1995 年 Blue Byte 角色扮演游戏《阿尔比恩》（Albion）GOG 版的简体中文汉化，正在制作，还没有可安装的版本。

## 做法

- 游戏数据来自玩家自己的 GOG 版光盘映像 `game.gog`，仓库不含原版文件和完整英文文本。
- 文本由 `tools/extract.py` 读出，译名统一取自 [`locales/zh-CN/glossary.tsv`](locales/zh-CN/glossary.tsv) 和 [`locales/zh-CN/keywords.tsv`](locales/zh-CN/keywords.tsv)，写法见 [`locales/zh-CN/STYLE.md`](locales/zh-CN/STYLE.md)。
- 译文在 [`locales/zh-CN/strings.json`](locales/zh-CN/strings.json)，只存原文指纹和译文。同一句原文在游戏里出现多处时共用一条。
- 程序基于 [M-HT/SR](https://github.com/M-HT/SR) 的 x86 静态重编译版本，增加双字节文字和高分辨率字形显示。

## 进度

| 部分 | 状态 |
| --- | --- |
| 文本提取 | 完成 |
| 名词表、关键词表 | 初稿完成 |
| 剧情与界面翻译 | 初译完成，待校对和进游戏核对 |
| 中文字体与显示 | 离线小样完成，未进游戏验证 |
| 关键词中文、英文输入 | 代码完成，未进游戏验证 |
| 数据打包 | 完成，写入后读回一致，未进游戏验证 |
| 图片文字 | 清点完成，重绘未开始 |

## 字体

| 原版字体 | 用在 | 替换字体 | 许可 |
| --- | --- | --- | --- |
| 正文体（带明暗的细体） | 对话、物品、菜单 | [霞鹜文楷 GB](https://github.com/lxgw/LxgwWenkaiGB) Medium | OFL 1.1 |
| 终端体（粗衬线等宽点阵） | 多伦多号终端 | [缝合像素字体](https://github.com/TakWolf/fusion-pixel-font) 12px 等宽 | OFL 1.1 |

终端体的西文和数字保留原版点阵。

## 编译

先按 SR 的说明从自己的 `MAIN.EXE` 生成 x86 汇编，再接入文字模块并烘焙字库：

```
python tools/patch_engine.py <SR 源码目录>
python tools/bake_font.py --body LXGWWenKaiGB-Medium.ttf --tech fusion-pixel-12px-monospaced-zh_hans.ttf --out cnfont.dat
```

`tests/render_text.py` 不启动游戏，只调用排版和写字函数，把示例文字渲染成图片。

## 提取与检查

```
python tools/extract.py --game "C:\Program Files\GOG Galaxy\Games\Albion"
python tools/check_glossary.py --libs original/cd/XLDLIBS
python tools/check_catalog.py --libs original/cd/XLDLIBS
```

## 生成中文版

程序文件目录里放 `SR-Main.exe`、`cnfont.dat`，以及 SR 官方 Windows 版的 `Albion.cfg` 和全部 DLL：

```
python tools/build.py --game "C:\Program Files\GOG Galaxy\Games\Albion" --runtime <程序文件目录> --out dist/Albion-CN
python tests/test_build.py --libs original/cd/XLDLIBS
```

生成的是独立文件夹，不改动 GOG 原目录。进游戏后按 [`docs/TESTING.md`](docs/TESTING.md) 逐项核对。

## 图片文字清点

3D 墙面、装饰和物件，2D 地图块，物品图标，战斗背景和自动地图图标里没有需要翻译的文字，飞船地面和货箱上只有数字。需要重绘的有四处：

| 位置 | 内容 |
| --- | --- |
| `PICTURE0.XLD` 19 至 26 号、片头、片尾 | “ALBION”藤蔓标题 |
| `FLICS0.XLD` 18 号 | 毛笔字“The End” |
| `INTRO.SMK` 结尾 | 对话框里的一句台词 |
| `CREDITS.SMK` | 石牌上的职务，人名保留原文 |

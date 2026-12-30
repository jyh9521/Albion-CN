# Albion 简体中文汉化

1995 年 Blue Byte 角色扮演游戏《阿尔比恩》（Albion）GOG 版的简体中文汉化版。安装器在 [Releases](https://github.com/jyh9521/Albion-CN/releases) 下载，需要自备 GOG 版游戏。

## 做法

- 游戏数据来自玩家自己的 GOG 版光盘映像 `game.gog`，仓库不含原版文件和完整英文文本。
- 文本由 `tools/extract.py` 读出，译名统一取自 [`locales/zh-CN/glossary.tsv`](locales/zh-CN/glossary.tsv) 和 [`locales/zh-CN/keywords.tsv`](locales/zh-CN/keywords.tsv)，写法见 [`locales/zh-CN/STYLE.md`](locales/zh-CN/STYLE.md)。
- 译文在 [`locales/zh-CN/strings.json`](locales/zh-CN/strings.json)，只存原文指纹和译文。同一句原文在游戏里出现多处时共用一条。
- 程序基于 [M-HT/SR](https://github.com/M-HT/SR) 的 x86 静态重编译版本，增加双字节文字和高分辨率字形显示。

## 进度

| 部分 | 状态 |
| --- | --- |
| 文本提取 | 完成 |
| 名词表、关键词表 | 完成 |
| 剧情与界面翻译 | 完成，全部译文已对照英文校对一遍，主线自动通关时显示正常，支线未逐条进游戏核对 |
| 中文字体与显示 | 完成，自动通关验证过 |
| 关键词中文、英文输入 | 代码完成，中文输入法等待人工测试 |
| 数据打包 | 完成，写入后读回一致，自动通关验证过 |
| 图片文字 | 重绘完成，视频已用程序自带的解码代码检查，未进游戏验证 |

## 安装

下载并运行 `Albion-CN-Setup-1.0.0.exe`。安装器会自动找到 GOG 版，也可以手动选择，然后用里面的 `game.gog` 生成一个独立的中文版文件夹，不改动 GOG 原目录。

- 只支持 GOG 英文版 1.38，`game.gog` 与支持的版本不同时不做任何改动。
- 默认装在 GOG 目录旁边；那里没有写入权限时，装到 `%LOCALAPPDATA%\Programs\Albion-CN`。约需 160 MB。
- 再次运行同一个安装器可以修复或卸载，运行新版安装器可以更新。更新时保留存档、`Albion.cfg` 和 `SETUP.INI`；卸载时保留存档和被改动过的文件。

## 字体

| 原版字体 | 用在 | 替换字体 | 许可 |
| --- | --- | --- | --- |
| 正文体（带明暗的细体） | 对话、物品、菜单 | [霞鹜文楷 GB](https://github.com/lxgw/LxgwWenkaiGB) Medium | OFL 1.1 |
| 终端体（粗衬线等宽点阵） | 多伦多号终端 | [缝合像素字体](https://github.com/TakWolf/fusion-pixel-font) 12px 等宽 | OFL 1.1 |
| 片头对话框的金色点阵 | 片头结尾 | 缝合像素字体 12px 等宽，按原字的明暗上色 | OFL 1.1 |
| 安色尔体 | 片尾石牌上的职务 | 霞鹜文楷 GB Medium | OFL 1.1 |
| 宽笔手写体 | 结局“剧终” | [马善政毛笔楷书](https://github.com/google/fonts/tree/main/ofl/mashanzheng) | OFL 1.1 |
| 藤蔓标题 | 主菜单、片头、片尾 | 手工绘制的字形，见 `src/art/title_glyphs.py` | 本项目 |

终端体的西文和数字也用缝合像素字体，横向加宽，配合原版的字距。

## 编译

先按 SR 的说明从自己的 `MAIN.EXE` 生成 x86 汇编，再接入文字模块并烘焙字库：

```
python tools/patch_engine.py <SR 源码目录>
python tools/bake_font.py --body LXGWWenKaiGB-Medium.ttf --tech fusion-pixel-12px-monospaced-zh_hans.ttf --out cnfont.dat
```

`tests/render_text.py` 不启动游戏，只调用排版和写字函数，把示例文字渲染成图片。`tests/startup.c` 同样不启动游戏，只对生成的文件夹执行原版开头的三项检查：游戏目录、`SOURCE_PATH` 和光盘。

编译时定义 `CN_AUTOTEST` 会得到自动操作版：窗口隐藏，从 `test.cmd` 逐行读取鼠标、键盘和截图命令，画面存进 `shots`。命令列表见 `src/engine/cn_test.c`。正式版不含这部分代码。

## 提取与检查

```
python tools/extract.py --game "C:\Program Files\GOG Galaxy\Games\Albion"
python tools/check_glossary.py --libs original/cd/XLDLIBS
python tools/check_catalog.py --libs original/cd/XLDLIBS
```

## 生成中文版

程序文件目录里放 `SR-Main.exe`、`cnfont.dat`，以及 SR 官方 Windows 版的 `Albion.cfg` 和全部 DLL：

```
python tools/draw_art.py --game "C:\Program Files\GOG Galaxy\Games\Albion" --fonts <字体目录> --out work/art
python tools/build.py --game "C:\Program Files\GOG Galaxy\Games\Albion" --runtime <程序文件目录> --out dist/Albion-CN --art work/art
python tests/test_build.py --libs original/cd/XLDLIBS
python tests/test_art.py --cd original/cd --art work/art --player <play_video.exe>
```

`draw_art.py` 需要 ffmpeg 和 Python 的 numpy、opencv-python、Pillow，约两分钟。`play_video.exe` 由 `tests/play_video.c` 和 SR 的 `smack.c` 编译得到。

生成安装器需要 Visual Studio 的 C++ 生成工具，以及 Python 的 fonttools：

```
python tools/build_installer.py --game <GOG 目录> --runtime <程序文件目录> --art work/art --font LXGWWenKaiGB-Medium.ttf --version 1.0.0
python tests/test_installer.py --setup dist/Albion-CN-Setup-1.0.0.exe --game <GOG 目录> --work <空目录>
```

安装包里没有原版文件：和光盘相同的文件只记名称和校验值，文本和图片存差异，视频只存改过的像素，安装时再合成并逐个核对 SHA-256。安装器界面和发布图里的标题由 `tools/title_layers.py` 从玩家自己的文件重绘，发布图用 `tools/draw_cover.py` 生成。

生成的是独立文件夹，不改动 GOG 原目录。进游戏后按 [`docs/TESTING.md`](docs/TESTING.md) 逐项核对。

## 图片文字

3D 墙面、装饰和物件，2D 地图块，物品图标，战斗背景和自动地图图标里没有需要翻译的文字，飞船地面和货箱上只有数字。需要重绘的有五处，都由程序从玩家自己的文件生成，仓库不含图片：

| 位置 | 内容 | 做法 |
| --- | --- | --- |
| `PICTURE0.XLD` 19 至 26 号、片头、片尾 | “ALBION”藤蔓标题 | 八张特写拼成高清原图，擦掉字母并补全眼睛和树影，再用原字母里的森林纹理画“阿尔比恩”，补上高光和白色辉光 |
| `FLICS0.XLD` 18 号 | 毛笔字“The End” | 换成“剧终”，逐帧沿用原来的淡入亮度 |
| `INTRO.SMK` 结尾 | 对话框里的一句台词 | 用开框前的画面还原字下的场景，再写中文 |
| `CREDITS.SMK` | 石牌上的职务 | 从十七块石牌取出没有字的石面，写上中文职务，人名保留原文 |
| `MAIN.EXE` 内的按钮 | 角色画面的“EXIT” | 游戏启动时把字母补成按钮底色，再写“退出”，普通、按下、选中三种状态都处理 |

片头标题上的红光、水球光效和移动轨迹保持原样，只替换标题本身。视频的调色板和声音数据不变。

## 许可证

工具代码采用 [MIT License](LICENSE)，译文采用 [CC BY-SA 4.0](LICENSE-translations.md)。随安装器附带的第三方组件见 [`src/installer/licenses/第三方组件.txt`](src/installer/licenses/第三方组件.txt)。游戏本体及相关素材的版权归各自权利人所有。

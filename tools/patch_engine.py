"""给本地的 SR 源码接入中文文字模块。

用法：python tools/patch_engine.py <SR 源码目录>

C 源码的改动以仓库里的原始提交为底稿，汇编改动以首次运行时备份的 seg01.inc.orig 为底稿，
所以可以反复运行。生成的汇编来自游戏主程序，只留在本地，不进入仓库。
"""
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SUB = "games/Albion/SR-Main"
BOM = b"\xef\xbb\xbf"

C_PATCHES = {
"Albion-timer.c": [
("        Game_TimerTick++;\n", """#if defined(CN_AUTOTEST)
        if (!CN_TestSpeed) continue;    /* 倍数为 0 就是暂停 */
        Game_TimerTick += CN_TestSpeed - 1;
#endif
        Game_TimerTick++;
"""),
("void CCALL Game_RunTimer(void)\n{\n", """#if defined(CN_AUTOTEST)
extern int CN_TestSpeed;
#endif

void CCALL Game_RunTimer(void)
{
#if defined(CN_AUTOTEST)
    while (!CN_TestSpeed && !Thread_Exit) SDL_Delay(1);
#endif
"""),
],
"Albion-BBOPM.c": [
('#include "Albion-BBOPM.h"\n', '#include "Albion-BBOPM.h"\n#include "cn_text.h"\n'),
('    pixel_map->stride = width * bytes_per_pixel;\n',
 '    pixel_map->stride = width * bytes_per_pixel;\n    if (bytes_per_pixel == 1) CN_NewSurface(pixel_map->buffer, width, height);\n'),
('            BASEMEM_Free(pixel_map->buffer);\n',
 '            CN_DeleteSurface(pixel_map->buffer, pixel_map->size);\n            BASEMEM_Free(pixel_map->buffer);\n'),
('    if (src_pixel_map->flags & BBOPM_TRANSPARENCY)\n    {\n        ASM_CopyRect',
 '    CN_CopyBegin(src, src_pixel_map->stride, dst, dst_pixel_map->stride, src_width, src_height);\n\n'
 '    if (src_pixel_map->flags & BBOPM_TRANSPARENCY)\n    {\n        ASM_CopyRect'),
('src_pixel_map->stride - src_width, dst_pixel_map->stride - src_width, src_width, src_height);\n    }\n    dst_pixel_map->flags',
 'src_pixel_map->stride - src_width, dst_pixel_map->stride - src_width, src_width, src_height);\n    }\n    CN_CopyEnd();\n    dst_pixel_map->flags'),
],
"Game_thread.c": [
('#include "display.h"\n', '#include "display.h"\n#include "cn_text.h"\n'),
('int Game_FlipThread(',
 'uint32_t CN_Layer[CN_LAYER_WIDTH * CN_LAYER_HEIGHT];\nint CN_TextVisible;\nstatic uint8_t CN_Screen[360 * 240];\n\nint Game_FlipThread('),
('        if (Game_AdvancedScaling)\n        {\n            Display_Adv',
 '        CN_TextVisible = CN_Compose(&(Game_FrameBuffer[Game_DisplayStart * 360]), CN_Screen, CN_Layer, CN_GetPalette());\n\n'
 '        if (Game_AdvancedScaling)\n        {\n            Display_Adv'),
('Display_Advanced_Flip_Procedure(&(Game_FrameBuffer[Game_DisplayStart * 360])', 'Display_Advanced_Flip_Procedure(CN_Screen'),
('Display_Flip_Procedure(&(Game_FrameBuffer[Game_DisplayStart * 360])', 'Display_Flip_Procedure(CN_Screen'),
],
"display/pc.c": [
('void Cleanup_Display(void)\n{\n}', 'void Cleanup_Display(void)\n{\n}\n\nconst uint32_t *CN_GetPalette(void)\n{\n    return &Game_Palette[0].pix;\n}'),
],
"main.c": [
('#include "input.h"\n', '''#include "input.h"
#include "cn_text.h"

#if defined(CN_AUTOTEST)
/* 自动测试在后台运行：不显示窗口，也不挪动真正的鼠标 */
#define SDL_ShowWindow(window) SDL_HideWindow(window)
#define SDL_WarpMouseInWindow(window, x, y) ((void) 0)
#endif
static SDL_Texture *CN_Texture;
static int CN_Composing;
static int CN_WindowShown;
extern uint32_t CN_Layer[];
extern int CN_TextVisible;
'''),
# 窗口线程必须是单线程 COM，否则 Windows 不给它文字输入接口，中文输入法收不到按键
('    Game_InitThreadConcurency();\n}\n\nvoid Game_InitThreadConcurency(void)', '''    if (thread_concurency_libs == 1) dyn_RoInitialize(0); // RO_INIT_SINGLETHREADED
    else if (thread_concurency_libs == 2) dyn_CoInitializeEx(NULL, 2); // COINIT_APARTMENTTHREADED
}

void Game_InitThreadConcurency(void)'''),
('static void Game_Display_Destroy(int post)\n{\n', '''static void Game_Display_Destroy(int post)
{
    if (CN_Texture != NULL)
    {
        SDL_DestroyTexture(CN_Texture);
        CN_Texture = NULL;
    }

'''),
('            SDL_ShowWindow(Game_Window);\n', '            SDL_ShowWindow(Game_Window);\n            CN_WindowShown = 1;\n'),
('int main (int argc, char *argv[])\n{\n', '''static int CN_Run(int argc, char *argv[]);

int main (int argc, char *argv[])
{
    int code;

    CN_LogStart();
    code = CN_Run(argc, argv);
    /* 窗口还没出现就结束，说明启动检查没有通过 */
    if (!CN_WindowShown) CN_LogFailure(code);
    return code;
}

static int CN_Run(int argc, char *argv[])
{
'''),
('static void Game_Event_Loop(void)\n{', '''/* 把高分辨率文字叠在游戏画面上 */
static void CN_DrawLayer(void)
{
    if (!CN_TextVisible) return;
    if (CN_Texture == NULL)
    {
        SDL_SetHint(SDL_HINT_RENDER_SCALE_QUALITY, "linear");
        CN_Texture = SDL_CreateTexture(Game_Renderer, SDL_PIXELFORMAT_ARGB8888, SDL_TEXTUREACCESS_STREAMING, CN_LAYER_WIDTH, CN_LAYER_HEIGHT);
        if (CN_Texture == NULL) return;
        SDL_SetTextureBlendMode(CN_Texture, SDL_BLENDMODE_BLEND);
    }
    SDL_UpdateTexture(CN_Texture, NULL, CN_Layer, CN_LAYER_WIDTH * 4);
    SDL_RenderCopy(Game_Renderer, CN_Texture, NULL, NULL);
}

/* 输入窗口打开时文字由输入法送来，对应的按键不再交给游戏 */
static int CN_FilterKey(const SDL_KeyboardEvent *key)
{
    SDL_Keycode sym = key->keysym.sym;

    if (!Game_InEnteringText || key->type != SDL_KEYDOWN) return 0;
    if (CN_Composing) return 1;
    if (key->keysym.mod & (KMOD_CTRL | KMOD_ALT)) return 0;
    if (sym >= 0x20 && sym < 0x7f) return 1;
    if (sym >= SDLK_KP_DIVIDE && sym <= SDLK_KP_PLUS) return 1;
    return sym >= SDLK_KP_1 && sym <= SDLK_KP_PERIOD && (key->keysym.mod & KMOD_NUM);
}

static void CN_UpdateInput(void)
{
    static uint32_t active = 2;
    uint32_t wanted = Game_InEnteringText ? 1 : 0;

    if (Game_Window == NULL || wanted == active) return;
    active = wanted;
    CN_Composing = 0;
    if (wanted)
    {
        /* 候选窗放在画面中部的输入框下面 */
        SDL_Rect rect;
        int width, height;

        SDL_GetWindowSize(Game_Window, &width, &height);
        rect.x = width / 3;
        rect.y = height / 2;
        rect.w = width / 3;
        rect.h = height / 12;
        SDL_SetTextInputRect(&rect);
        SDL_StartTextInput();
    }
    else SDL_StopTextInput();
}

static void Game_Event_Loop(void)
{'''),
('        NumEvents = SDL_PeepEvents(', '        CN_UpdateInput();\n        CN_PointerUpdate();\n#if defined(CN_AUTOTEST)\n        CN_TestUpdate();\n#endif\n        NumEvents = SDL_PeepEvents('),
('            case SDL_KEYDOWN:\n            case SDL_KEYUP:\n                if (!event', '''            case SDL_TEXTEDITING:
                CN_Composing = event.edit.text[0] != 0;
                break;
            case SDL_TEXTINPUT:
                CN_Composing = 0;
                if (Game_InEnteringText && !VK_Visible && ((Game_KQueueWrite + 1) & (GAME_KQUEUE_LENGTH - 1)) != Game_KQueueRead)
                {
                    Game_EventKQueue[Game_KQueueWrite] = event;
                    Game_KQueueWrite = (Game_KQueueWrite + 1) & (GAME_KQUEUE_LENGTH - 1);
                }
                break;
            case SDL_KEYDOWN:
            case SDL_KEYUP:
                if (!VK_Visible && CN_FilterKey(&event.key)) break;
                if (!event'''),
('                            VirtualKeyboard_Draw();\n', '                            CN_DrawLayer();\n                            VirtualKeyboard_Draw();\n#if defined(CN_AUTOTEST)\n                            CN_TestPresent();\n#endif\n'),
('    if ( SDL_Init (SDL_INIT_VIDEO) != 0 )', '    SDL_SetHint("SDL_IME_SHOW_UI", "1");\n    if ( SDL_Init (SDL_INIT_VIDEO) != 0 )'),
('    Game_BuildRTable();\n\n    if ((sizeof', '''    if (!CN_Init())
    {
        SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_ERROR, "Albion", "cnfont.dat is missing or damaged", NULL);
        Game_Cleanup();
        return -7;
    }

    Game_BuildRTable();

    if ((sizeof'''),
],
"Albion-proc-events.c": [
('#include "input.h"\n', '#include "input.h"\n#include "cn_text.h"\n'),
('        switch(cevent->type)\n        {\n            case SDL_KEYDOWN:', '''        switch(cevent->type)
        {
            case SDL_TEXTINPUT:
                {
                    uint8_t text[64];
                    int i, count = CN_FromUTF8(cevent->text.text, text, sizeof(text));

                    for (i = 0; i < count; i++)
                    {
                        if (((Game_KBufferWrite + 1) & (GAME_KBUFFER_LENGTH - 1)) == Game_KBufferRead) break;
                        Game_KBuffer[Game_KBufferWrite] = text[i];
                        Game_KBufferWrite = (Game_KBufferWrite + 1) & (GAME_KBUFFER_LENGTH - 1);
                    }
                }
                break;
            case SDL_KEYDOWN:'''),
],
}


def double_byte(char, ptr, skip):
    """判断 [ebp-char] 和 [ptr] 是否组成双字节字符，不是则跳到 skip。"""
    return f"""cmp byte [ebp-{char}], 0xa1
jb near {skip}
mov eax, [ebp-{ptr}]
cmp byte [eax], 0xa1
jb near {skip}
"""


def printer(label, char, ptr, opm, y, font, marks, tail):
    skip = f"cn_single_{label}"
    return f"""{double_byte(char, ptr, skip)}xor ecx, ecx
mov cx, [loc_199972]
push ecx
xor ecx, ecx
mov cx, [loc_199970]
push ecx
xor ecx, ecx
mov cl, [eax]
push ecx
xor ecx, ecx
mov cl, [ebp-{char}]
push ecx
push dword [ebp-{font}]
movsx ecx, word [ebp-{y}]
push ecx
mov ecx, [loc_19997E]
sar ecx, 0x10
push ecx
push dword [ebp-{opm}]
call CN_Char
add esp, 32
inc dword [ebp-{ptr}]
add [loc_199980], ax
mov byte [ebp-{marks[0]}], 0xff
mov byte [ebp-{marks[1]}], 0xff
jmp {tail}
{skip}:
"""


def advance(label, char, ptr, font, marks, action):
    skip = f"cn_single_{label}"
    return f"""{double_byte(char, ptr, skip)}inc dword [ebp-{ptr}]
push dword [ebp-{font}]
call CN_Advance
add esp, 4
mov byte [ebp-{marks[0]}], 0xff
mov byte [ebp-{marks[1]}], 0xff
{action}{skip}:
"""


def add_width(tail):
    return f"add [loc_199980], ax\njmp {tail}\n"


WRAP = """dec eax
add [loc_199980], ax
mov edx, [loc_19997E]
sar edx, 0x10
xor eax, eax
mov ax, [loc_199984]
cmp edx, eax
jge near loc_96EDB
inc word [loc_199980]
jmp loc_96D2C
"""

# 标签后插入的代码
INSERTS = {
"loc_9308F": printer("9308F", "0x8", "0x1c", "0x28", "0x14", "0x24", ("0x4", "0xc"), "loc_931A3"),
"loc_936BA": printer("936BA", "0x8", "0x1c", "0x28", "0x14", "0x24", ("0x4", "0xc"), "loc_937CE"),
"loc_9389A": printer("9389A", "0x8", "0x20", "0x2c", "0x18", "0x28", ("0x4", "0xc"), "loc_939D7"),
"loc_94020": advance("94020", "0xc", "0x20", "0x1c", ("0x8", "0x10"), add_width("loc_93FD0")),
"loc_94205": advance("94205", "0x8", "0x28", "0x1c", ("0x4", "0xc"), add_width("loc_9419E")),
"loc_96DC3": advance("96DC3", "0xc", "0x20", "0x1c", ("0x8", "0x10"), WRAP),
"loc_9732D": advance("9732D", "0x10", "0x38", "0x30", ("0xc", "0x4"),
                     "add [loc_19997E], ax\n" + add_width("loc_97453")),
"loc_96B7A": """push dword [ebp-0x8]
push dword loc_196E9C
call CN_Break
add esp, 8
test eax, eax
jz near cn_no_break
mov [ebp-0x18], eax
jmp loc_96BC0
cn_no_break:
""",
# 关键词：输入英文原词也能对应到中文
"loc_44298": """push ecx
push edx
push eax
call CN_Alias
add esp, 4
pop edx
pop ecx
""",
# 输入框：退格删掉整个汉字，汉字放不下时不留半个
"loc_7C4CF": """xor eax, eax
mov al, [ebp-0x8]
push eax
push dword [ebp-0x10]
call CN_InputFits
add esp, 8
test eax, eax
jz near loc_7C591
""",
}

INSERT_CALL = "push eax\npush ecx\npush edx\ncall {}\npop edx\npop ecx\npop eax\n"
INSERTS["loc_8AAE9"] = INSERT_CALL.format("CN_PointerHide")

BACKSPACE = """mov eax, [ebp-0x10]
push eax
call CN_Backspace
add esp, 4
"""

# 原版字形画完后也记录下来，供高分辨率文字层使用
DRAW = """cn_draw_glyph:
push eax
push edx
push ebx
push ecx
movzx esi, word [esp+0x1c]
push esi
movzx esi, word [esp+0x1c]
push esi
movzx esi, word [esp+0x1c]
push esi
push ecx
push ebx
push edx
push eax
call CN_GlyphBegin
add esp, 28
pop ecx
pop ebx
pop edx
pop eax
push dword [esp+0xc]
push dword [esp+0xc]
push dword [esp+0xc]
call dword near [ecx+0x22]
call CN_GlyphEnd
ret 0xc

"""

# 图片按钮：照常画图，再补上文字
BUTTON = """cn_draw_button:
pushad
push dword [esp+0x28]
push dword [esp+0x28]
call loc_7014A
popad
pushad
push dword [esp+0x28]
push ebx
push edx
push eax
call CN_Button
add esp, 16
popad
ret 8

"""

# 投影：edi 目标，esi 换色表，ecx 宽，edx 高，ebx 行尾到下一行的距离
SHADE = """pushad
add ebx, ecx
push ebx
push edx
push ecx
push esi
push edi
call CN_Shade
add esp, 20
popad
"""

# 画指针：先问要不要交给系统显示，要的话只留背景
POINTER = """cn_draw_pointer:
pushad
lea eax, [ebx-0x1a]
push eax
call CN_PointerDraw
add esp, 4
test eax, eax
popad
jz near loc_100000
rep movsb
ret

"""

# 飞溅的粒子会自己再生出粒子，几个怪同时被打倒时能把 1000 个图像位全部占满，法术和怪物就申请不到了。
# 用到 700 个以后不再生成新粒子，余下的留给别的动画。
PARTICLE = """cn_new_particle:
cmp word [loc_176D24], 700
jb near loc_53871
xor eax, eax
ret

"""

# 读档时会重新建立地图改动记录和对话记录，原版不归还旧的，内存登记表只有 400 格，
# 不退出游戏连续读档几十次后，进入大地图就会因为登记表用满而崩溃。这里先归还旧记录再读。
RELOAD = """cn_load_changes:
push eax
push edx
mov eax, [edx]
test eax, eax
jz short cn_load_changes_go
call loc_20418
cn_load_changes_go:
pop edx
pop eax
jmp loc_202DE

cn_load_dialogues:
push eax
mov eax, [loc_15E590]
test eax, eax
jz short cn_load_dialogues_go
call loc_20418
cn_load_dialogues_go:
pop eax
jmp loc_48670

"""

# 登记表给每份资源记使用次数，但只留了一个字节，到 255 就不再往上加，归还时却照样减。
# 大范围法术能让三百来个粒子共用一张图，还回 255 个以后，图在仍有粒子使用时就被清掉，战斗随即报错退出。
# 超出 255 的次数另记一份，归还时先扣这一份。登记表每项 17 字节，共 400 项。eax 是登记项的地址。
USES = """cn_extra_uses_of:
push edx
push ecx
sub eax, loc_1871A8
cmp eax, 6800
jae short cn_extra_uses_none
xor edx, edx
mov ecx, 17
div ecx
lea eax, [eax*4+cn_extra_uses]
pop ecx
pop edx
ret
cn_extra_uses_none:
xor eax, eax
pop ecx
pop edx
ret

cn_extra_uses_add:
push eax
call cn_extra_uses_of
test eax, eax
jz short cn_extra_uses_add_end
inc dword [eax]
cn_extra_uses_add_end:
pop eax
ret

cn_extra_uses_clear:
push eax
call cn_extra_uses_of
test eax, eax
jz short cn_extra_uses_clear_end
mov dword [eax], 0x0
cn_extra_uses_clear_end:
pop eax
ret

cn_extra_uses_take:
push eax
call cn_extra_uses_of
test eax, eax
jz short cn_extra_uses_take_end
cmp dword [eax], 0x0
jz short cn_extra_uses_take_end
dec dword [eax]
or eax, eax
cn_extra_uses_take_end:
pop eax
ret

"""

NAMES = ["CN_Char", "CN_Advance", "CN_Break", "CN_GlyphBegin", "CN_GlyphEnd", "CN_Alias", "CN_Backspace", "CN_InputFits",
         "CN_Shade", "CN_Button", "CN_PointerDraw", "CN_PointerHide", "CN_PointerMoved", "CN_SpritesFull"]
SMALL_FONTS = ["loc_13F5D3", "loc_13F5F9", "loc_13F691", "loc_13F6B7"]
LINE_GAP = 3
TEST = ["loc_22D7F", "loc_22E88", "loc_22F38", "loc_82103", "loc_8B739", "loc_8B808", "loc_8BC7D", "loc_8BE4D", "loc_95EE4", "loc_96683", "loc_95BF7", "loc_95742", "loc_9580B",
        "cn_draw_pointer", "loc_137CBC",         "loc_13F5D3", "loc_13F74F", "loc_13F763", "loc_199880", "loc_199960", "loc_19997C", "loc_199982", "loc_199984"]
DATA = ["loc_13F691", "loc_13F782", "loc_1892A8", "loc_13F5F9", "loc_138A90", "loc_153B32", "loc_14A48C"]


# 怪物倒下时要复制一份图像，图像位（共 1000 个）用完就复制不到，原程序没有检查，会直接崩溃。
# 复制不到时改用怪物原来的图像，连原来的图像也没有就跳过这段动画。
FALLING = """mov [ebp-0x10], eax
test eax, eax
jnz near cn_sprite_copied
mov eax, [ebp-0x18]
mov eax, [eax+0x1e]
mov [ebp-0x10], eax
push dword [loc_176D24]
push eax
call CN_SpritesFull
add esp, 8
cmp dword [ebp-0x10], 0x0
jnz near cn_sprite_kept
mov esp, ebp
pop ebp
pop edi
pop esi
pop ecx
pop ebx
ret
cn_sprite_copied:"""


def replace_once(text, old, new, where):
    if text.count(old) != 1:
        raise SystemExit(f"{where}：找到 {text.count(old)} 处，应为 1 处：{old[:70]!r}")
    return text.replace(old, new)


def patch_c(sr):
    for name, pairs in C_PATCHES.items():
        text = subprocess.run(["git", "-C", str(sr), "show", f"HEAD:{SUB}/{name}"],
                              capture_output=True, check=True).stdout.decode("latin1").replace("\r\n", "\n")
        for old, new in pairs:
            text = replace_once(text, old.encode().decode("latin1"), new.encode().decode("latin1"), name)
        data = text.encode("latin1")
        (sr / SUB / name).write_bytes(data if data.isascii() else BOM + data)


def original(path):
    backup = path.with_name(path.name + ".orig")
    if not backup.exists():
        shutil.copyfile(path, backup)
    return backup.read_text("latin1").replace("\r\n", "\n")


def patch_asm(folder):
    lines = original(folder / "seg01.inc").split("\n")
    where = {line[:-1]: i for i, line in enumerate(lines) if line.endswith(":")}
    edits, near = {}, set()
    for label, code in INSERTS.items():
        i = where[label]
        # 入口在栈检查之前插入，其余在标签之后
        edits[i] = lines[i] + "\n" + code.rstrip("\n")
        near.update(range(i - 500, i + 500))

    # 两处按字节退格：退格键，以及文字超出输入框宽度时
    start, stop = where["loc_7C471"], where["loc_7C591"]
    drops = [i for i in range(start, stop) if lines[i] == "dec word [eax+0x20]"]
    if len(drops) != 2:
        raise SystemExit(f"输入框：找到 {len(drops)} 处退格，应为 2 处")
    for i in drops:
        edits[i] = BACKSPACE.rstrip("\n")
        near.update(range(i - 200, i + 200))

    draws = [i for i, line in enumerate(lines) if line == "call dword near [esi+0x22]"]
    if len(draws) != 3:
        raise SystemExit(f"字形绘制：找到 {len(draws)} 处，应为 3 处")
    for i in draws:
        edits[i] = "call cn_draw_glyph"

    images = [i for i in range(where["loc_7AA5A"], where["loc_7B85E"]) if lines[i] == "call loc_7014A"]
    if len(images) != 8:
        raise SystemExit(f"图片按钮：找到 {len(images)} 处，应为 8 处")
    for i in images:
        edits[i] = "call cn_draw_button"

    # 弹出窗口的投影：先记下被压暗的文字
    shades = [i for i, line in enumerate(lines) if line == "call loc_E14BB"]
    if len(shades) != 1:
        raise SystemExit(f"投影：找到 {len(shades)} 处，应为 1 处")
    edits[shades[0]] = SHADE + lines[shades[0]]

    blits = [i for i, line in enumerate(lines) if line == "call loc_100000"]
    if len(blits) != 3:
        raise SystemExit(f"鼠标指针：找到 {len(blits)} 处，应为 3 处")
    for i in blits:
        edits[i] = "call cn_draw_pointer"
    # 游戏自己设定指针位置后，系统指针要跟过去
    moves = [i for i in range(where["loc_8AC30"], where["loc_8AC4C"]) if lines[i] == "mov [loc_183604], eax"]
    if len(moves) != 1:
        raise SystemExit(f"指针位置：找到 {len(moves)} 处，应为 1 处")
    edits[moves[0]] = lines[moves[0]] + "\n" + INSERT_CALL.format("CN_PointerMoved").rstrip("\n")

    first, last = where["loc_528FC"], where["loc_5299A"]
    copied = [i for i in range(first, last) if lines[i] == "mov [ebp-0x10], eax" and lines[i - 1] == "call loc_53AA5"]
    kept = [i for i in range(first, last) if lines[i] == "mov [edx+0x1e], eax"]
    if len(copied) != 1 or len(kept) != 1:
        raise SystemExit(f"怪物倒下：找到 {len(copied)} 处和 {len(kept)} 处，应各为 1 处")
    edits[copied[0]] = FALLING
    edits[kept[0]] = lines[kept[0]] + "\ncn_sprite_kept:"

    sparks = [i for i in range(where["loc_9AB51"], where["loc_9ADE8"] + 100) if lines[i] == "call loc_53871"]
    if len(sparks) != 2:
        raise SystemExit(f"粒子：找到 {len(sparks)} 处，应为 2 处")
    for i in sparks:
        edits[i] = "call cn_new_particle"

    for old, new, count in (("loc_202DE", "cn_load_changes", 4), ("loc_48670", "cn_load_dialogues", 2)):
        loads = [i for i, line in enumerate(lines) if line == f"call {old}"]
        if len(loads) != count:
            raise SystemExit(f"读档：{old} 找到 {len(loads)} 处，应为 {count} 处")
        for i in loads:
            edits[i] = f"call {new}"

    # 战斗中发疯或惊慌的人由游戏代为行动。怪物恢复后会取消代管，队员却没有取消，
    # 喂过治疯药以后仍整场不执行命令。这里让队员走怪物那条取消代管的路。
    cured = next(i for i in range(where["loc_4B3BA"], where["loc_4B3F0"]) if lines[i].startswith("jz short "))
    if lines[cured] != "jz short loc_4B3F0":
        raise SystemExit("解除代管：原代码不符")
    edits[cured] = "jz near loc_4B445"

    full = [i for i in range(where["loc_82E93"], where["loc_82EF3"]) if lines[i] == "cmp eax, 0xff"]
    fresh = [i for i, line in enumerate(lines) if line == "mov byte [eax+0x3], 0x1"]
    given = [i for i in range(where["loc_8BC7D"], where["loc_8BD10"]) if lines[i] == "mov al, [eax+0x3]"]
    if len(full) != 1 or len(fresh) != 2 or len(given) != 1:
        raise SystemExit(f"使用次数：找到 {len(full)}、{len(fresh)}、{len(given)} 处，应为 1、2、1 处")
    edits[full[0]] = """cmp eax, 0xff
jnz short cn_use_counted
mov eax, [ebp-0xc]
call cn_extra_uses_add
cmp eax, eax
cn_use_counted:"""
    for i in fresh:
        edits[i] = lines[i] + "\ncall cn_extra_uses_clear"
    edits[given[0]] = "call cn_extra_uses_take\njnz near loc_8BD6B\n" + lines[given[0]]
    for i in full + fresh + given:
        near.update(range(i - 200, i + 200))

    # 文字框会把每行先画进缓存图再贴到屏幕，清晰字形跟不过去，改为直接画在屏幕上
    cache = [i for i, line in enumerate(lines) if line == "mov word [loc_140248], 0x1"]
    if len(cache) != 1:
        raise SystemExit(f"文字缓存：找到 {len(cache)} 处，应为 1 处")
    edits[cache[0]] = "mov word [loc_140248], 0x0"

    short = re.compile(r"^(j(?!ecxz|cxz)\w+) short ")
    out = []
    for i, line in enumerate(lines):
        if i in edits:
            line = edits[i]
        elif i in near:
            line = short.sub(lambda m: "jmp " if m[1] == "jmp" else m[1] + " near ", line)
        out.append(line)
    head = where["loc_9308F"]
    while not (out[head].startswith("loc_") and lines[head + 1].startswith("push dword") and "CHK" in lines[head + 2]):
        head -= 1
    out[head] = DRAW + POINTER + BUTTON + PARTICLE + RELOAD + USES + out[head]
    (folder / "seg01.inc").write_text("\n".join(out), "latin1", newline="\n")

    data = {}
    for seg in ("seg07.inc", "seg09.inc"):
        data[seg] = original(folder / seg)
    # 8 点高的四种字体行距由 1 点改为 3 点，给汉字留出行间空隙
    for name in SMALL_FONTS:
        head, tail = data["seg07.inc"].split(f"\n{name}:\n")
        rows = tail.split("\n", 9)
        if rows[8] != "db 1":
            raise SystemExit(f"{name}：行距应为 db 1，实际是 {rows[8]}")
        rows[8] = f"db {LINE_GAP}"
        data["seg07.inc"] = head + f"\n{name}:\n" + "\n".join(rows)
    # 主内存池上限由 7,000,000 字节加大到 14,000,000：不退出游戏连续玩很久后，
    # 原上限会在进入战斗、载入怪物图像时用满，而申请失败后原代码仍往空指针写，程序随即退出
    data["seg07.inc"] = replace_once(data["seg07.inc"], "\nloc_1344D5:\ndb 192\ndb 207\ndb 106\ndb 0\n",
                                     "\nloc_1344D5:\ndb 128\ndb 159\ndb 213\ndb 0\n", "内存池上限")
    data["seg09.inc"] = data["seg09.inc"].rstrip("\n") + "\ncn_extra_uses:\nresb 1600\n"
    for name in DATA:
        seg = next(s for s, t in data.items() if f"\n{name}:\n" in t)
        data[seg] = replace_once(data[seg], f"\n{name}:\n", f"\n{name}:\n_{name}:\n", seg)
    for seg, text in data.items():
        (folder / seg).write_text(text, "latin1", newline="\n")

    main = original(folder / "Albion-main.asm")
    block = "%ifidn __OUTPUT_FORMAT__, win32\n" + "".join(f"%define {n} _{n}\n" for n in NAMES) + "%endif\n"
    block += "".join(f"extern {n}\n" for n in NAMES) + "".join(f"global _{n}\nglobal {n}\n" for n in DATA)
    # 离线检查用到的入口，只在带 CN_TEST 编译时导出
    block += "%ifdef CN_TEST\n" + "".join(f"%define {n} _{n}\nglobal {n}\n" for n in TEST) + "%endif\n"
    main = replace_once(main, '%include "macros.inc"\n', '%include "macros.inc"\n' + block, "Albion-main.asm")
    (folder / "Albion-main.asm").write_text(main, "latin1", newline="\n")


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    sr = Path(sys.argv[1]).resolve()
    for name in ("cn_text.c", "cn_text.h", "cn_log.c", "cn_pointer.c", "cn_button.c", "cn_test.c"):
        # 加上 BOM，编译器才会按 UTF-8 读取中文注释
        (sr / SUB / name).write_bytes(BOM + (ROOT / "src/engine" / name).read_bytes())
    patch_c(sr)
    patch_asm(sr / SUB / "x86")
    print("已接入中文文字模块")


if __name__ == "__main__":
    main()

/* 离线检查：不启动游戏，只调用重编译代码里的排版和写字函数，把结果存成原始 RGB 图片。
 *
 * 用法：render_text <输入文件> <输出文件> [fresh]
 * 默认先在同一位置写一遍别的文字再擦掉，模拟连续翻页；加 fresh 则跳过这一步，两者结果应完全相同。
 * 输入：360*240 字节背景，256*3 字节调色板，2 份 7104 字节字体，然后若干段文字：
 *       int16 x、y、宽、高，uint8 字体组、样式、对齐、墨色，uint16 长度，文字。
 * 输出：1440x960 RGB；标准输出给出每段的行数和高度。
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <windows.h>
#include "Game_defs.h"
#include "Albion-BBOPM.h"
#include "cn_text.h"
#undef main

/* 这个标签在汇编里没有带下划线的名字 */
#pragma comment(linker, "/alternatename:_loc_8B6BB=loc_8B6BB")

extern uint8_t loc_82103[], loc_8B739[], loc_8B808[], loc_8BC7D[], loc_8BE4D[], loc_8B6BB[], loc_95EE4[];
extern uint8_t loc_13F5D3[], loc_13F74F[], loc_13F763[];
extern uint8_t loc_9580B[];
extern void loc_95742(void), loc_95BF7(void);
extern uint8_t *loc_199880[], *loc_199960[];
extern uint16_t loc_19997C, loc_199982, loc_199984;

static __declspec(naked) void alloc_handle(void)
{
    __asm {
        push ecx
        push edx
        push 1
        push 16384
        call calloc
        add esp, 8
        push eax
        push 1
        push 4
        call calloc
        add esp, 8
        pop edx
        mov [eax], edx
        pop edx
        pop ecx
        ret
    }
}
static __declspec(naked) void lock_handle(void) { __asm { mov eax, [eax] } __asm { ret } }
static __declspec(naked) void nothing(void) { __asm { ret } }

static void divert(uint8_t *from, void *to)
{
    DWORD old;
    VirtualProtect(from, 5, PAGE_EXECUTE_READWRITE, &old);
    from[0] = 0xe9;
    *(int32_t *) (from + 1) = (int32_t) ((uint8_t *) to - from - 5);
}

static void show(OPM_Struct *opm, int height, uint8_t *result)
{
    __asm {
        push ebx
        push result
        mov eax, opm
        xor edx, edx
        mov ebx, height
        xor ecx, ecx
        call loc_95BF7
        pop ebx
    }
}

static int box_height;

/* 代替原版的文字框函数：省去窗口和等待按键，只画第一屏 */
static void __cdecl show_box(OPM_Struct *opm, uint8_t *result)
{
    printf("%d 行，高 %d\n", *(uint16_t *) result, *(int32_t *) (result + 2));
    show(opm, box_height, result);
}
static __declspec(naked) void text_box(void)
{
    __asm {
        pushad
        push edx
        push eax
        call show_box
        add esp, 8
        popad
        ret
    }
}

/* 从游戏显示文字框的入口进去，缓存等状态与实际游戏一致 */
static void display(OPM_Struct *opm, const char *text)
{
    __asm {
        push ebx
        mov eax, opm
        mov edx, text
        xor ebx, ebx
        call loc_95742
        pop ebx
    }
}

/* 用普通字体写满一行“新闻快讯”，内容与随后的文字不同 */
static void old_text(OPM_Struct *opm, int16_t *box, int style, uint8_t *ink)
{
    OPM_Struct window;
    char text[] = "\xd0\xc2\xce\xc5\xbf\xec\xd1\xb6" "14 HP 72 " "\xd0\xc2\xce\xc5\xbf\xec\xd1\xb6";

    memset(ink, 0, 12);
    *(uint16_t *) (ink + 0) = 6;
    *(uint8_t **) (ink + 6) = loc_13F74F;
    ink[11] = style;
    loc_199960[0] = (uint8_t *) box;
    loc_199984 = box[2];
    OPM_CreateVirtualOPM(opm, &window, box[0], box[1], box[2], box[3]);
    box_height = box[3];
    display(&window, text);
}

static int widget_key(void *window, uint8_t *widget, int key)
{
    /* 直接验证 C 部分的键入规则 */
    uint16_t *length = (uint16_t *) (widget + 0x20);
    uint8_t *text = *(uint8_t **) (widget + 0x1c);
    (void) window;
    if (key == 8) { if (*length) CN_Backspace(widget); }
    else if (CN_InputFits(widget, key)) text[(*length)++] = key;
    text[*length] = 0;
    return *length;
}

int main(int argc, char **argv)
{
    static uint8_t back[360 * 240], frame[360 * 240], screen[360 * 240], pal[768], fonts[2][7104];
    static uint32_t layer[CN_LAYER_WIDTH * CN_LAYER_HEIGHT], palette[256];
    static uint8_t ink[12], *ink_ptr = ink;
    uint8_t *handles[2];
    OPM_Struct opm, window;
    FILE *in, *out;
    int i, x, y, shown;
    int16_t box[4];
    uint8_t style[4];
    uint16_t length;

    if (argc < 3 || !CN_Init() || (in = fopen(argv[1], "rb")) == NULL) return 1;
    fread(back, 1, sizeof(back), in);
    fread(pal, 1, sizeof(pal), in);
    fread(fonts, 1, sizeof(fonts), in);
    for (i = 0; i < 256; i++) palette[i] = 0xff000000u | (pal[i * 3] << 16) | (pal[i * 3 + 1] << 8) | pal[i * 3 + 2];

    divert(loc_82103, alloc_handle);
    divert(loc_8B739, lock_handle);
    divert(loc_8B6BB, lock_handle);
    divert(loc_8B808, nothing);
    divert(loc_8BC7D, nothing);
    divert(loc_8BE4D, nothing);
    divert(loc_95EE4, nothing);
    divert(loc_9580B, text_box);
    handles[0] = fonts[0];
    handles[1] = fonts[1];
    for (i = 0; i < 10; i++) *(uint8_t ***) (loc_13F5D3 + i * 0x26 + 0x1a) = &handles[i / 5];

    memcpy(frame, back, sizeof(frame));
    OPM_New(360, 240, 1, &opm, frame);
    loc_19997C = 0;
    loc_199982 = 0;
    loc_199880[0] = ink_ptr;

    if (argc == 3)
    {
        /* 每一段都先在亮背景上写黄色的旧文字，画完后整屏换成新背景 */
        long start = ftell(in);
        memset(frame, 200, sizeof(frame));
        while (fread(box, 2, 4, in) == 4 && fread(style, 1, 4, in) == 4 && fread(&length, 2, 1, in) == 1)
        {
            fseek(in, length, SEEK_CUR);
            old_text(&opm, box, style[1], ink);
        }
        fseek(in, start, SEEK_SET);
        memcpy(frame, back, sizeof(frame));
    }

    while (fread(box, 2, 4, in) == 4 && fread(style, 1, 4, in) == 4 && fread(&length, 2, 1, in) == 1)
    {
        char *text = (char *) calloc(1, length + 1);

        fread(text, 1, length, in);
        *(uint16_t *) (ink + 0) = style[3];
        *(uint16_t *) (ink + 2) = 0;
        *(uint16_t *) (ink + 4) = 0;
        *(uint8_t **) (ink + 6) = style[0] ? loc_13F763 : loc_13F74F;
        ink[10] = style[2];
        ink[11] = style[1];
        loc_199960[0] = (uint8_t *) box;
        loc_199984 = box[2];
        OPM_CreateVirtualOPM(&opm, &window, box[0], box[1], box[2], box[3]);
        box_height = box[3];
        display(&window, text);
    }

    {
        static uint8_t widget[0x40], buffer[32];
        const uint8_t keys[] = { 'A', 0xb0, 0xa2, 0xb6, 0xfb, 8, 0xb0, 0xa2, 0xb1, 0xc8, 'x' };
        *(uint16_t *) (widget + 0x1a) = 6;
        *(uint8_t **) (widget + 0x1c) = buffer;
        for (i = 0; i < (int) sizeof(keys); i++) widget_key(NULL, widget, keys[i]);
        printf("输入框：%d 字节", *(uint16_t *) (widget + 0x20));
        for (i = 0; buffer[i]; i++) printf(" %02x", buffer[i]);
        printf("\n");
    }

    shown = CN_Compose(frame, screen, layer, palette);
    printf("文字层：%d，还原后与背景不同的像素：", shown);
    for (i = 0, x = 0; i < 360 * 240; i++) x += screen[i] != back[i];
    printf("%d\n", x);

    out = fopen(argv[2], "wb");
    for (y = 0; y < CN_LAYER_HEIGHT; y++)
        for (x = 0; x < CN_LAYER_WIDTH; x++)
        {
            uint32_t base = palette[screen[(y / CN_SCALE) * 360 + x / CN_SCALE]], over = layer[y * CN_LAYER_WIDTH + x];
            int a = over >> 24, shift;
            for (shift = 16; shift >= 0; shift -= 8)
                fputc((((over >> shift) & 255) * a + ((base >> shift) & 255) * (255 - a)) / 255, out);
        }
    fwrite(frame, 1, sizeof(frame), out);
    fclose(out);

    {
        /* 文字被盖住一阵后，画面碰巧对上一半时不得冒出残字；原样放回时要完整恢复 */
        static uint8_t covered[360 * 240], before[360 * 240];
        int half, different = 0;

        memcpy(covered, frame, sizeof(frame));
        memcpy(before, screen, sizeof(before));
        for (i = 0; i < 360 * 240; i++) frame[i] = covered[i] ^ 0x55;
        for (i = 0; i < 40; i++) CN_Compose(frame, screen, layer, palette);
        for (i = 0; i < 360 * 240; i++) if ((i / 360 + i % 360) & 1) frame[i] = covered[i];
        half = CN_Compose(frame, screen, layer, palette);
        memcpy(frame, covered, sizeof(frame));
        shown = CN_Compose(frame, screen, layer, palette);
        for (i = 0; i < 360 * 240; i++) different += screen[i] != before[i];
        printf("盖住后残字：%d，放回后文字层：%d，不同的像素：%d\n", half, shown, different);
    }

    {
        /* 同一句话先写在花背景上，换成黑底后原处重写，再不擦除重写一遍：
         * 旧字的阴影和黑底同色，还原出来的背景仍应全黑 */
        int16_t line[4] = { 40, 40, 200, 20 };
        int pass, wrong[2];

        for (i = 0; i < 360 * 240; i++) frame[i] = 200 + i % 7;
        old_text(&opm, line, 0, ink);
        memset(frame, 192, sizeof(frame));
        for (pass = 0; pass < 2; pass++)
        {
            old_text(&opm, line, 0, ink);
            shown = CN_Compose(frame, screen, layer, palette);
            for (i = 0, wrong[pass] = 0; i < 360 * 240; i++) wrong[pass] += screen[i] != 192;
        }
        printf("黑底重写后文字层：%d，混进旧背景的像素：%d、%d\n", shown, wrong[0], wrong[1]);
    }
    return 0;
}

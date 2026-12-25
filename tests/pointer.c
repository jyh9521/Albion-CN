/* 检查鼠标指针的两种画法，不打开游戏窗口。
 * 用法：pointer.exe <字体检查的输入文件> <输出.bmp>，全部通过时返回 0。 */
#include <stdio.h>
#include <string.h>
#include <SDL.h>
#include "Game_defs.h"
#include "Game_vars.h"
#include "cn_text.h"
#undef main

extern void cn_draw_pointer(void);
extern uint8_t loc_137CBC[];

static uint8_t pointer[0x1a + 1024], under[1024], out[1024];

static void blit(int count)
{
    uint8_t *image = pointer + 0x1a, *source = under, *target = out;

    __asm {
        pushad
        cld
        xor edx, edx
        mov ecx, count
        mov ebx, image
        mov esi, source
        mov edi, target
        call cn_draw_pointer
        popad
    }
}

static int report(const char *name, int ok)
{
    printf("%s：%s\n", name, ok ? "通过" : "失败");
    return !ok;
}

int main(int argc, char **argv)
{
    int width = *(uint16_t *) (loc_137CBC + 4), height = *(uint16_t *) (loc_137CBC + 6), count = width * height;
    int i, drawn = 0, failed = 0;
    uint8_t pal[768];
    uint32_t *palette = (uint32_t *) CN_GetPalette();
    SDL_Cursor *first, *second;
    FILE *in = (argc == 3) ? fopen(argv[1], "rb") : NULL;

    if (in == NULL || SDL_Init(SDL_INIT_VIDEO) != 0) return 2;
    fseek(in, 360 * 240, SEEK_SET);
    fread(pal, 1, 768, in);
    fclose(in);
    for (i = 0; i < 256; i++) palette[i] = (pal[i * 3] << 16) | (pal[i * 3 + 1] << 8) | pal[i * 3 + 2];

    /* 和原版一样由图案数据拼出指针 */
    *(int16_t *) (pointer + 0x0e) = -*(int16_t *) loc_137CBC;
    *(int16_t *) (pointer + 0x10) = -*(int16_t *) (loc_137CBC + 2);
    *(uint16_t *) (pointer + 0x12) = width;
    *(uint16_t *) (pointer + 0x14) = height;
    memcpy(pointer + 0x1a, *(uint8_t **) (loc_137CBC + 8), count);
    memset(under, 200, sizeof(under));

    blit(count);
    for (i = 0; i < count; i++) drawn += under[i] != 200;
    failed |= report("没有窗口时由游戏自己画", drawn > 0);

    Picture_Width = 1280;
    Picture_Height = 960;
    Game_Window = SDL_CreateWindow("test", 0, 0, 1280, 960, SDL_WINDOW_HIDDEN);
    SDL_Delay(20);
    CN_PointerUpdate();
    first = SDL_GetCursor();
    memset(under, 200, sizeof(under));
    memset(out, 0, sizeof(out));
    blit(count);
    for (drawn = i = 0; i < count; i++) drawn += out[i] != 200 || under[i] != 200;
    failed |= report("交给系统后画面里不留指针", drawn == 0);

    CN_PointerHide();
    SDL_Delay(20);
    CN_PointerUpdate();
    failed |= report("短暂收起时不闪烁", SDL_GetCursor() == first);
    SDL_Delay(200);
    CN_PointerUpdate();
    second = SDL_GetCursor();
    failed |= report("游戏隐藏指针时一起隐藏", second != first);
    blit(count);
    SDL_Delay(20);
    CN_PointerUpdate();
    failed |= report("再次显示", SDL_GetCursor() == first);

    {
        /* 从系统取回指针，确认图案和热点 */
        SDL_Surface *picture = SDL_CreateRGBSurfaceWithFormat(0, 96, 128, 32, SDL_PIXELFORMAT_ARGB8888);
        extern int read_cursor(uint32_t *pixels, int width, int height, int *hot_x, int *hot_y);
        int hot_x = -1, hot_y = -1;

        SDL_FillRect(picture, NULL, 0xff405070);
        failed |= report("系统接受指针图案", read_cursor(picture->pixels, 96, 128, &hot_x, &hot_y));
        printf("原图 %dx%d，热点 %d,%d；放大后热点 %d,%d\n", width, height, loc_137CBC[0], loc_137CBC[2], hot_x, hot_y);
        SDL_SaveBMP(picture, argv[2]);
    }
    fflush(stdout);
    return failed;
}

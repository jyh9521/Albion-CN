/* 鼠标指针：把游戏当前的指针图案交给系统显示。
 * 原版把指针画进画面，只有画面刷新时才移动，而且按 360x240 的格子跳动，还会被限制在弹出菜单里。
 * 交给系统后，指针跟手移动，画面里也不再另画一个。
 * Albion.cfg 里 Display_MouseCursor 改成 minimal 或 none，或者锁定鼠标时，仍由游戏自己画。 */
#include <string.h>
#include "Game_defs.h"
#include "Game_vars.h"
#include "Albion-proc-events.h"
#include "cn_text.h"

#define MAX_PIXELS 1024
#define HIDE_DELAY 150      /* 换图案时会短暂收起指针，超过这个时间才算真的隐藏 */
#define UPDATE_DELAY 10

typedef struct {
    int width, height, hot_x, hot_y;
    uint32_t pixels[MAX_PIXELS];
} Picture;

static SDL_SpinLock lock;
static uint8_t shape[0x1a + MAX_PIXELS];    /* 游戏线程写入的图案 */
static int shape_ready, visible, moved;
static uint32_t hidden_at;
static volatile int system_pointer;         /* 1 表示由系统显示，游戏不用画 */

static int read16(const uint8_t *p) { return (int16_t) (p[0] | (p[1] << 8)); }

/* 游戏要画指针时调用。返回 1 表示不用画。 */
uint32_t CCALL CN_PointerDraw(const uint8_t *pointer)
{
    int width = read16(pointer + 0x12), height = read16(pointer + 0x14);

    if (width <= 0 || height <= 0 || width * height > MAX_PIXELS) return 0;
    SDL_AtomicLock(&lock);
    memcpy(shape, pointer, 0x1a + width * height);
    shape_ready = visible = 1;
    SDL_AtomicUnlock(&lock);
    return system_pointer;
}

/* 游戏收起指针时调用 */
void CCALL CN_PointerHide(void)
{
    SDL_AtomicLock(&lock);
    if (visible) hidden_at = SDL_GetTicks();
    visible = 0;
    SDL_AtomicUnlock(&lock);
}

/* 游戏自己挪动指针时调用，例如拖动滑块 */
void CCALL CN_PointerMoved(void)
{
    moved = 1;
}

static void take_picture(Picture *picture, const uint32_t *palette)
{
    int i;

    memset(picture, 0, sizeof(Picture));
    picture->hot_x = -read16(shape + 0x0e);
    picture->hot_y = -read16(shape + 0x10);
    picture->width = read16(shape + 0x12);
    picture->height = read16(shape + 0x14);
    for (i = 0; i < picture->width * picture->height; i++)
        if (shape[0x1a + i] != shape[0x0c]) picture->pixels[i] = palette[shape[0x1a + i]] | 0xff000000u;
}

static int limit(int value, int size)
{
    return (value < 0) ? 0 : (value >= size) ? size - 1 : value;
}

/* 按窗口大小放大，和画面里的像素一样大 */
static SDL_Surface *enlarge(const Picture *picture, int *hot_x, int *hot_y)
{
    int width = (picture->width * (int) Picture_Width + 180) / 360;
    int height = (picture->height * (int) Picture_Height + 120) / 240;
    int x, y;
    SDL_Surface *surface;

    if (width < 1) width = 1;
    if (height < 1) height = 1;
    surface = SDL_CreateRGBSurfaceWithFormat(0, width, height, 32, SDL_PIXELFORMAT_ARGB8888);
    if (surface == NULL) return NULL;
    for (y = 0; y < height; y++)
    {
        uint32_t *row = (uint32_t *) ((uint8_t *) surface->pixels + y * surface->pitch);
        for (x = 0; x < width; x++)
            row[x] = picture->pixels[(y * picture->height / height) * picture->width + x * picture->width / width];
    }
    /* 热点取所在格子的中心 */
    *hot_x = limit((picture->hot_x * 2 + 1) * (int) Picture_Width / 720, width);
    *hot_y = limit((picture->hot_y * 2 + 1) * (int) Picture_Height / 480, height);
    return surface;
}

/* 在窗口线程里反复调用 */
void CN_PointerUpdate(void)
{
    static Picture current, fresh;
    static SDL_Cursor *cursor, *blank;
    static uint32_t last, picture_width, picture_height;
    static uint8_t empty[1];
    uint32_t now = SDL_GetTicks();
    int show;

    if (Game_Window == NULL || Display_MouseLocked || Game_MouseCursor != 0)
    {
        system_pointer = 0;
        return;
    }
    if (now - last < UPDATE_DELAY) return;
    last = now;

    SDL_AtomicLock(&lock);
    show = shape_ready && (visible || now - hidden_at < HIDE_DELAY);
    if (show) take_picture(&fresh, CN_GetPalette());
    SDL_AtomicUnlock(&lock);

    if (blank == NULL) blank = SDL_CreateCursor(empty, empty, 8, 1, 0, 0);
    if (show && (cursor == NULL || picture_width != Picture_Width || picture_height != Picture_Height || memcmp(&fresh, &current, sizeof(Picture)) != 0))
    {
        int hot_x, hot_y;
        SDL_Surface *surface = enlarge(&fresh, &hot_x, &hot_y);
        SDL_Cursor *next = (surface != NULL) ? SDL_CreateColorCursor(surface, hot_x, hot_y) : NULL;

        SDL_FreeSurface(surface);
        if (next == NULL)
        {
            /* 系统不接受这个图案，退回由游戏自己画 */
            system_pointer = 0;
            if (blank != NULL) SDL_SetCursor(blank);
            return;
        }
        SDL_SetCursor(next);
        if (cursor != NULL) SDL_FreeCursor(cursor);
        cursor = next;
        current = fresh;
        picture_width = Picture_Width;
        picture_height = Picture_Height;
    }
    system_pointer = 1;
    if (show && SDL_GetCursor() != cursor) SDL_SetCursor(cursor);
    if (!show && blank != NULL && SDL_GetCursor() != blank) SDL_SetCursor(blank);

    if (moved)
    {
        moved = 0;
        if (SDL_GetMouseFocus() == Game_Window && SDL_GetKeyboardFocus() == Game_Window) Game_RepositionMouse();
    }
}

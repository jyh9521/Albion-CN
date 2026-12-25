/* 取回系统当前指针，画到给定的 32 位图像上，供 pointer.c 使用 */
#include <windows.h>
#include <stdint.h>
#include <SDL.h>

int read_cursor(uint32_t *pixels, int width, int height, int *hot_x, int *hot_y)
{
    /* SDL 把系统句柄放在 SDL_Cursor 的第二个成员 */
    HCURSOR cursor = ((HCURSOR *) SDL_GetCursor())[1];
    BITMAPINFO info = { { sizeof(BITMAPINFOHEADER), 0, 0, 1, 32, BI_RGB } };
    ICONINFO icon;
    HDC dc = CreateCompatibleDC(NULL);
    HBITMAP bitmap;
    void *bits;

    if (!GetIconInfo(cursor, &icon)) return 0;
    *hot_x = icon.xHotspot;
    *hot_y = icon.yHotspot;
    info.bmiHeader.biWidth = width;
    info.bmiHeader.biHeight = -height;
    bitmap = CreateDIBSection(dc, &info, DIB_RGB_COLORS, &bits, NULL, 0);
    SelectObject(dc, bitmap);
    memcpy(bits, pixels, width * height * 4);
    if (!DrawIconEx(dc, 0, 0, cursor, 0, 0, 0, NULL, DI_NORMAL)) return 0;
    GdiFlush();
    memcpy(pixels, bits, width * height * 4);
    return 1;
}

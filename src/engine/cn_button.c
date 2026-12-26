/* 物品、商店等画面右下角的 EXIT 按钮。
 * 图案嵌在 MAIN.EXE 里，56x16，依次是普通、按下、选中三种状态。文字只有 7 点高，写不下汉字，
 * 所以启动时把字母补成按钮底色，画按钮时再用高分辨率文字写上“退出”。 */
#include "cn_text.h"

#define WIDTH 56
#define HEIGHT 16
#define FIRST 16        /* 字母所在的列 */
#define LAST 38

extern uint8_t loc_138A90[];        /* 按钮图案 */
extern uint8_t loc_13F5F9[];        /* 普通字体的粗体 */
extern uint16_t loc_1892A8;

/* 字母是银灰色，底色是红、橙、黑，按颜色号就能分开；最下一行还有几点反光 */
static int is_letter(int color, int bottom)
{
    return (color >= 194 && color <= 199) || (color >= 243 && color <= 255) || (bottom && color >= 232 && color <= 234);
}

void CN_ButtonInit(void)
{
    int frame, row, x;

    for (frame = 0; frame < 3; frame++)
        for (row = 0; row < 7; row++)
        {
            uint8_t *line = loc_138A90 + (frame * HEIGHT + row + (frame == 1 ? 6 : 4)) * WIDTH;
            uint8_t clean[WIDTH];

            for (x = FIRST - 1; x <= LAST; x++)
            {
                int left = x, right = x;

                while (left >= FIRST - 1 && is_letter(line[left], row == 6)) left--;
                while (right < LAST + 4 && is_letter(line[right], row == 6)) right++;
                clean[x] = line[(left < FIRST - 1 || right - x < x - left) ? right : left];
            }
            for (x = FIRST - 1; x <= LAST; x++) line[x] = clean[x];
        }
}

/* 画完一张按钮图后调用，不是 EXIT 按钮时什么也不做 */
void CCALL CN_Button(OPM_Struct *opm, int32_t x, int32_t y, const uint8_t *image)
{
    int frame;

    if (image < loc_138A90 || image >= loc_138A90 + 3 * WIDTH * HEIGHT) return;
    frame = (int) (image - loc_138A90) / (WIDTH * HEIGHT);
    /* 抵消写字时按字体基线做的调整 */
    y += (frame == 1 ? 5 : 3) - ((int16_t) loc_1892A8 - (int16_t) (loc_13F5F9[10] | (loc_13F5F9[11] << 8)));
    CN_Char(opm, x + 18, y, loc_13F5F9, 0xcd, 0xcb, 1, 0);
    CN_Char(opm, x + 28, y, loc_13F5F9, 0xb3, 0xf6, 1, 0);
}

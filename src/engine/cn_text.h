/* 中文文字：双字节字符的排版、低分辨率占位和高分辨率显示。 */
#if !defined(_CN_TEXT_H_INCLUDED_)
#define _CN_TEXT_H_INCLUDED_

#include "Game_defs.h"
#include "Albion-BBOPM.h"

/* 高分辨率文字层相对 360x240 画面的倍数 */
#define CN_SCALE 4
#define CN_LAYER_WIDTH (360 * CN_SCALE)
#define CN_LAYER_HEIGHT (240 * CN_SCALE)

#ifdef __cplusplus
extern "C" {
#endif

int CN_Init(void);

/* 由重编译代码调用 */
int32_t CCALL CN_Char(OPM_Struct *opm, int32_t x, int32_t y, const uint8_t *font, uint32_t lead, uint32_t trail, uint32_t ink, uint32_t shadow);
int32_t CCALL CN_Advance(const uint8_t *font);
uint8_t * CCALL CN_Break(uint8_t *line, uint8_t *end);
void CCALL CN_GlyphBegin(OPM_Struct *opm, int32_t x, int32_t y, const uint8_t *font, uint32_t glyph, uint32_t ink, uint32_t shadow);
void CCALL CN_GlyphEnd(void);
const char * CCALL CN_Alias(const char *word);
void CCALL CN_Backspace(uint8_t *widget);
uint32_t CCALL CN_InputFits(uint8_t *widget, uint32_t byte);

void CCALL CN_Shade(uint8_t *area, const uint8_t *table, int32_t width, int32_t height, int32_t stride);

/* EXIT 按钮，定义在 cn_button.c */
void CN_ButtonInit(void);
void CCALL CN_Button(OPM_Struct *opm, int32_t x, int32_t y, const uint8_t *image);

/* 由画面代码调用 */
void CN_NewSurface(uint8_t *buffer, int width, int height);
void CN_DeleteSurface(uint8_t *buffer, unsigned int size);
void CN_CopyBegin(uint8_t *src, int src_stride, uint8_t *dst, int dst_stride, int width, int height);
void CN_CopyEnd(void);
/* 返回 1 表示文字层有内容；screen 是去掉占位文字后的画面 */
int CN_Compose(const uint8_t *framebuffer, uint8_t *screen, uint32_t *layer, const uint32_t *palette);

/* 当前调色板，定义在 display/pc.c */
const uint32_t *CN_GetPalette(void);

/* 运行记录和启动失败提示，定义在 cn_log.c */
void CN_LogStart(void);
void CN_LogFailure(int code);

/* 鼠标指针，定义在 cn_pointer.c；前三个由重编译代码调用 */
uint32_t CCALL CN_PointerDraw(const uint8_t *pointer);
void CCALL CN_PointerHide(void);
void CCALL CN_PointerMoved(void);
void CN_PointerUpdate(void);

/* 自动测试，定义在 cn_test.c */
void CN_TestUpdate(void);
void CN_TestPresent(void);

/* 输入法：把 UTF-8 文本转成游戏编码，返回字节数 */
int CN_FromUTF8(const char *text, uint8_t *out, int size);

#ifdef __cplusplus
}
#endif

#endif

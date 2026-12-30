/* 中文文字：双字节字符的排版、低分辨率占位和高分辨率显示。
 *
 * 原版在 360x240 的 8 位画面里写字，字高 8 点，放不下汉字。这里仍在原位置画一个
 * 低分辨率占位字，同时记下它的位置、画前和画后的像素。显示时把画面与记录比对，
 * 仍与占位字一致的地方还原成背景，再在 4 倍分辨率的文字层上画出清晰字形。
 * 光标、弹出窗口等盖住文字时像素不再一致，文字层会自动让开。
 * 判断文字是否还在时，笔画和周围的背景都要对得上。阴影不算：它是黑色，和暗背景分不开。
 */
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "cn_text.h"
#include <SDL.h>

#define SLOTS (94 * 94)
#define CELL 20
#define MAX_STAMPS 6144
#define HASH_SIZE 8192
#define MAX_SURFACES 16
#define NO_SHADOW 0xffff
#define SHOW_PERCENT 35
#define SMALL_INK 12
#define SMALL_PERCENT 90
#define SMALL_INK_PERCENT 75
#define SURE_INK 5
#define LOST_FRAMES 30
#define FOUND_PERCENT 80

typedef struct {
    uint32_t magic;
    uint32_t cjk[2][2][SLOTS];      /* [字体][小/大] 字形偏移 */
    uint32_t latin[2][3][256];      /* [字体][8x8/8x16/16x16] 字形偏移 */
    uint16_t unicode[SLOTS];
} FontFile;

typedef struct {
    uint8_t *addr;
    int stride;
    uint32_t seq;
    int next;
    uint32_t glyph;
    uint32_t seen;                  /* 最近一次确认还在画面上是第几帧 */
    int16_t x0, y0, x1, y1;         /* 单元内未被裁掉的范围 */
    uint16_t ink, shadow;
    uint8_t w, h, style, top, bold, live;
    uint8_t bg[CELL * CELL], post[CELL * CELL];
    uint8_t solid[CELL * CELL];     /* 属于笔画的像素 */
    const uint8_t *table;           /* 弹出窗口的投影等把文字压暗时用的换色表，没有则为 NULL */
    uint8_t dark[CELL * CELL];      /* 像素被压暗的次数 */
    uint8_t best_ink, best_back;    /* 显示期间笔画和背景最多对上过百分之几 */
} Stamp;

/* 颜色表：每种墨色 7 级，1 到 6 由字形使用 */
extern uint8_t loc_13F782[];
/* 科技字体的字体结构从这里开始，普通字体在它前面 */
extern uint8_t loc_13F691[];
extern uint16_t loc_1892A8;

static FontFile *font_file;
static long font_size;
static Stamp *stamps;
static int hash_head[HASH_SIZE];
/* 每 4 KB 内存里的记录数，用来快速跳过不含文字的复制 */
static uint16_t pages[1 << 20];
static uint32_t sequence;
static uint32_t frames;
static SDL_mutex *lock;
static struct { uint8_t *buffer; int height; } surfaces[MAX_SURFACES];
static int surface_next;
static uint8_t row_shade[2][CN_SCALE * CELL];

static char *alias_data;
static struct { const char *en, *zh; } *aliases;
static int alias_count;

static int word_at(const uint8_t *p) { return p[0] | (p[1] << 8); }
static int is_double(uint32_t c) { return c >= 0xa1 && c <= 0xfe; }

static void *read_file(const char *name, long *size)
{
    FILE *f = fopen(name, "rb");
    char *data = NULL;
    long length;

    if (f == NULL) return NULL;
    fseek(f, 0, SEEK_END);
    length = ftell(f);
    fseek(f, 0, SEEK_SET);
    if (length > 0) data = (char *) malloc(length + 1);
    if (data != NULL && fread(data, 1, length, f) != (size_t) length)
    {
        free(data);
        data = NULL;
    }
    fclose(f);
    if (data != NULL) data[length] = 0;
    *size = length;
    return data;
}

static void load_aliases(void)
{
    long size;
    char *p, *end;
    int lines = 0;

    alias_data = (char *) read_file("cnwords.dat", &size);
    if (alias_data == NULL) return;
    end = alias_data + size;
    for (p = alias_data; p < end; p++) if (*p == '\n') lines++;
    aliases = malloc((lines + 1) * sizeof(*aliases));
    if (aliases == NULL) return;
    for (p = alias_data; p < end; )
    {
        char *line_end = strchr(p, '\n'), *tab;
        if (line_end == NULL) break;
        *line_end = 0;
        tab = strchr(p, '\t');
        if (tab != NULL)
        {
            *tab = 0;
            aliases[alias_count].en = p;
            aliases[alias_count].zh = tab + 1;
            alias_count++;
        }
        p = line_end + 1;
    }
}

int CN_Init(void)
{
    int i, style;
    /* 原版普通字体由上到下的明暗级别；科技字体是单一颜色 */
    static const uint8_t shades[8] = { 2, 2, 3, 3, 4, 4, 5, 5 };

    lock = SDL_CreateMutex();
    stamps = (Stamp *) calloc(MAX_STAMPS, sizeof(Stamp));
    if (lock == NULL || stamps == NULL) return 0;
    for (i = 0; i < HASH_SIZE; i++) hash_head[i] = -1;
    for (style = 0; style < 2; style++)
        for (i = 0; i < CN_SCALE * CELL; i++)
            row_shade[style][i] = style ? 3 : shades[(i / 5) & 7];

    font_file = (FontFile *) read_file("cnfont.dat", &font_size);
    if (font_file != NULL && (font_size < (long) sizeof(FontFile) || font_file->magic != 0x314e4341))
    {
        free(font_file);
        font_file = NULL;
    }
    if (font_file == NULL)
    {
        fprintf(stderr, "Error: cnfont.dat is missing or damaged\n");
        return 0;
    }
    load_aliases();
    CN_ButtonInit();
    return 1;
}

/* ---- 字形 ---- */

static const uint8_t *glyph_blob(uint32_t offset)
{
    if (font_file == NULL || offset == 0 || (long) offset + 2 > font_size) return NULL;
    return (const uint8_t *) font_file + offset;
}

static uint32_t cjk_offset(int style, int big, uint32_t slot)
{
    uint32_t offset;
    if (font_file == NULL || slot >= SLOTS) return 0;
    offset = font_file->cjk[style][big][slot];
    if (offset == 0) offset = font_file->cjk[0][big][slot];
    return offset;
}

/* blob：宽、高，然后逐行 4 位灰度 */
static int coverage(const uint8_t *blob, int x, int y, int bold)
{
    int w = blob[0], h = blob[1], value = 0, i;

    if (y < 0 || y >= h) return 0;
    for (i = 0; i <= bold; i++)
    {
        int sx = x - i;
        if (sx >= 0 && sx < w)
        {
            uint8_t byte = blob[2 + y * ((w + 1) >> 1) + (sx >> 1)];
            int v = (sx & 1) ? (byte & 15) : (byte >> 4);
            if (v > value) value = v;
        }
    }
    return value;
}

/* ---- 占位记录 ---- */

static unsigned int hash_of(const uint8_t *addr)
{
    return ((unsigned int) (uintptr_t) addr * 2654435761u) >> 19;
}

static void unlink_stamp(int index)
{
    int *link = &hash_head[hash_of(stamps[index].addr)];
    while (*link != -1 && *link != index) link = &stamps[*link].next;
    if (*link == index) *link = stamps[index].next;
    stamps[index].live = 0;
    pages[(uintptr_t) stamps[index].addr >> 12]--;
}

static int main_surface(const uint8_t *addr, int stride)
{
    int i;
    if (stride != 360) return -1;
    for (i = 0; i < MAX_SURFACES; i++)
        if (surfaces[i].buffer != NULL && addr >= surfaces[i].buffer - 360 && addr < surfaces[i].buffer + 360 * surfaces[i].height) return i;
    return -1;
}

/* 找一条空记录。没有空位时丢掉最久没见到的那条，长对话里一直显示着的人名不会被滚动的文字挤掉。 */
static int new_stamp(void)
{
    static int cursor;
    int i, oldest = -1;

    for (i = 0; i < 64; i++)
    {
        cursor = (cursor + 1) % MAX_STAMPS;
        if (!stamps[cursor].live) return cursor;
        if (oldest < 0 || (int32_t) (stamps[cursor].seen - stamps[oldest].seen) < 0) oldest = cursor;
    }
    unlink_stamp(oldest);
    return oldest;
}

/* 笔画、背景各对上多少，够不够说明文字还在 */
typedef struct { int ink, ink_hit, back, back_hit, dark, dark_hit; } Match;

static void match_pixel(Match *m, const Stamp *s, int k, int same)
{
    if (s->dark[k] && s->solid[k]) { m->dark++; m->dark_hit += same; }
    if (s->solid[k]) { m->ink++; m->ink_hit += same; }
    else if (s->post[k] == s->bg[k]) { m->back++; m->back_hit += same; }
}

static int still_there(const Match *m)
{
    int ink = SHOW_PERCENT, back = SHOW_PERCENT;

    if (m->ink <= SMALL_INK && (m->ink < SURE_INK || m->ink_hit < m->ink))
    {
        /* 省略号、句号之类只有几个笔画像素，容易和窗口边框碰巧同色，背景要对得更严；
         * 数字彼此很像，6 能对上 8 的一半笔画，笔画也要对得更严。
         * 笔画一个不差时不必这样：物品数量的格子边缘会被图标重画。 */
        ink = SMALL_INK_PERCENT;
        back = SMALL_PERCENT;
    }
    return m->ink_hit > 0 && m->ink_hit * 100 >= m->ink * ink && m->back_hit * 100 >= m->back * back
        && m->dark_hit * 100 >= m->dark * SHOW_PERCENT;
}

/* 画面上的字消失一阵以后，要对得和当初差不多才算重新出现。
 * 记录会一直留着，等弹出窗口关闭、背景放回时接着用；第一人称画面里大片同色的墙面
 * 却可能碰巧对上一小半，冒出残缺的旧字。 */
static int back_again(const Stamp *s, const Match *m)
{
    int ink = s->best_ink ? s->best_ink : 100, back = s->best_ink ? s->best_back : 100;

    if (frames - s->seen <= LOST_FRAMES || main_surface(s->addr + s->y0 * s->stride + s->x0, s->stride) < 0) return 1;
    return m->ink_hit * 10000 >= m->ink * ink * FOUND_PERCENT && m->back_hit * 10000 >= m->back * back * FOUND_PERCENT;
}

/* 标出笔画像素，返回个数。分不出笔画和阴影时，所有画过的像素都算。 */
static int find_solid(Stamp *s)
{
    uint8_t ink[256] = { 0 };
    int shade, pass, x, y, count = 0;

    for (shade = 1; shade <= 6; shade++) ink[loc_13F782[(s->ink & 0xff) * 7 + shade]] = 1;
    if (s->shadow != NO_SHADOW)
        for (shade = 1; shade <= 6; shade++) ink[loc_13F782[(s->shadow & 0xff) * 7 + shade]] = 0;
    for (pass = 0; pass < 2 && count == 0; pass++)
        for (y = s->y0; y < s->y1; y++)
            for (x = s->x0; x < s->x1; x++)
            {
                int k = y * CELL + x;
                s->solid[k] = s->post[k] != s->bg[k] && (pass || ink[s->post[k]]);
                count += s->solid[k];
            }
    return count;
}

/* 存入一条记录。同一位置的同一个字只留最新的一条。 */
static void push_stamp(const Stamp *source)
{
    Stamp *s;
    int i, x, y, index;
    Stamp fresh = *source;

    for (i = hash_head[hash_of(fresh.addr)]; i != -1; )
    {
        Stamp *old = &stamps[i];
        int next = old->next;
        if (old->addr == fresh.addr && old->stride == fresh.stride && old->glyph == fresh.glyph && old->table == fresh.table && old->w == fresh.w && old->h == fresh.h)
        {
            /* 没有先擦除就重画时，画前的像素里还是上一次的占位字。
             * 先确认旧字真的还在：黑色背景和旧字的阴影同色，单看一个像素会误认。 */
            int drawn;
            Match m = { 0 };
            for (y = fresh.y0 > old->y0 ? fresh.y0 : old->y0; y < fresh.y1 && y < old->y1; y++)
                for (x = fresh.x0 > old->x0 ? fresh.x0 : old->x0; x < fresh.x1 && x < old->x1; x++)
                    match_pixel(&m, old, y * CELL + x, fresh.bg[y * CELL + x] == old->post[y * CELL + x]);
            drawn = still_there(&m);
            for (y = fresh.y0; drawn && y < fresh.y1; y++)
                for (x = fresh.x0; x < fresh.x1; x++)
                {
                    int k = y * CELL + x;
                    if (x >= old->x0 && x < old->x1 && y >= old->y0 && y < old->y1 && old->post[k] != old->bg[k] && fresh.bg[k] == old->post[k])
                        fresh.bg[k] = old->bg[k];
                }
            unlink_stamp(i);
        }
        i = next;
    }

    /* 压暗后的颜色分不出笔画，沿用压暗前的判断 */
    if (fresh.table == NULL && find_solid(&fresh) == 0) return;

    index = new_stamp();
    s = &stamps[index];
    *s = fresh;
    s->seq = ++sequence;
    s->seen = frames;
    s->best_ink = s->best_back = 0;
    s->live = 1;
    s->next = hash_head[hash_of(s->addr)];
    hash_head[hash_of(s->addr)] = index;
    pages[(uintptr_t) s->addr >> 12]++;
}

static void grab(const Stamp *s, uint8_t *out)
{
    int y;
    for (y = s->y0; y < s->y1; y++) memcpy(out + y * CELL + s->x0, s->addr + y * s->stride + s->x0, s->x1 - s->x0);
}

/* 设定单元位置并按画布裁剪，完全不可见时返回 0 */
static int place(Stamp *s, OPM_Struct *opm, int x, int y, int w, int h)
{
    int left = opm->clip_x, top = opm->clip_y;
    int right = left + opm->clip_width, bottom = top + opm->clip_height;

    x += opm->origin_x;
    y += opm->origin_y;
    s->w = w;
    s->h = h;
    s->x0 = (x < left) ? left - x : 0;
    s->y0 = (y < top) ? top - y : 0;
    s->x1 = (x + w > right) ? right - x : w;
    s->y1 = (y + h > bottom) ? bottom - y : h;
    if (s->x0 >= s->x1 || s->y0 >= s->y1) return 0;
    s->stride = opm->stride;
    s->addr = (uint8_t *) opm->buffer + y * opm->stride + x;
    return 1;
}

/* 区域里仍然看得到的一条记录 */
typedef struct { uint32_t seq; int index, col, row, x0, y0, x1, y1; } Found;

static int found_newest_first(const void *a, const void *b)
{
    int32_t d = (int32_t) (((const Found *) b)->seq - ((const Found *) a)->seq);
    return (d > 0) - (d < 0);
}

/* 找出区域里仍然看得到的文字，从新到旧排列。
 * 像素先由最新的字认领，旧字只能用剩下的，免得碰巧相似的旧字被当成还在。 */
static int find_visible(const uint8_t *area, int stride, int width, int height, Found **result)
{
    static Found *found;
    static uint8_t *claimed;
    static size_t claimed_size;
    size_t need = (size_t) width * height;
    int i, x, y, count = 0, kept = 0;

    if (found == NULL) found = (Found *) malloc(MAX_STAMPS * sizeof(Found));
    if (found == NULL) return 0;
    for (i = 0; i < MAX_STAMPS; i++)
    {
        const Stamp *s = &stamps[i];
        Found *f = &found[count];
        ptrdiff_t delta;

        if (!s->live || s->stride != stride) continue;
        if (s->addr + CELL * stride < area || s->addr >= area + (ptrdiff_t) height * stride) continue;
        delta = s->addr - area + CELL * stride + CELL;
        f->row = (int) (delta / stride) - CELL;
        f->col = (int) (delta % stride) - CELL;
        /* 只复制了半个字时，按落在区域里的部分计算 */
        f->x0 = (s->x0 + f->col < 0) ? -f->col : s->x0;
        f->y0 = (s->y0 + f->row < 0) ? -f->row : s->y0;
        f->x1 = (s->x1 + f->col > width) ? width - f->col : s->x1;
        f->y1 = (s->y1 + f->row > height) ? height - f->row : s->y1;
        if (f->x0 >= f->x1 || f->y0 >= f->y1) continue;
        f->seq = s->seq;
        f->index = i;
        count++;
    }
    if (count == 0) return 0;
    if (need > claimed_size)
    {
        uint8_t *more = (uint8_t *) realloc(claimed, need);
        if (more == NULL) return 0;
        claimed = more;
        claimed_size = need;
    }
    memset(claimed, 0, need);
    qsort(found, count, sizeof(Found), found_newest_first);
    for (i = 0; i < count; i++)
    {
        const Found f = found[i];
        const Stamp *s = &stamps[f.index];
        Match match = { 0 };

        for (y = f.y0; y < f.y1; y++)
            for (x = f.x0; x < f.x1; x++)
            {
                int k = y * CELL + x;
                match_pixel(&match, s, k, s->addr[y * stride + x] == s->post[k] && !claimed[(size_t) (y + f.row) * width + x + f.col]);
            }
        if (!still_there(&match) || !back_again(s, &match)) continue;
        stamps[f.index].seen = frames;
        for (y = f.y0; y < f.y1; y++)
            for (x = f.x0; x < f.x1; x++)
            {
                int k = y * CELL + x;
                if (s->post[k] != s->bg[k] && s->addr[y * stride + x] == s->post[k]) claimed[(size_t) (y + f.row) * width + x + f.col] = 1;
            }
        found[kept++] = f;
    }
    *result = found;
    return kept;
}

/* 画面的一块区域即将按换色表压暗：给里面的文字另存一份压暗后的记录。
 * 原记录保留，窗口关闭、背景放回以后仍然有效。 */
void CCALL CN_Shade(uint8_t *area, const uint8_t *table, int32_t width, int32_t height, int32_t stride)
{
    static Stamp dark;
    uintptr_t page = ((uintptr_t) area - CELL * stride - CELL) >> 12, last = ((uintptr_t) area + (ptrdiff_t) height * stride) >> 12;
    Found *found;
    int i, x, y;

    if (stamps == NULL || sequence == 0 || stride < width || width <= 0 || height <= 0) return;
    while (page <= last && pages[page] == 0) page++;
    if (page > last) return;

    SDL_LockMutex(lock);
    /* 从旧到新存，保持原来的先后次序 */
    for (i = find_visible(area, stride, width, height, &found) - 1; i >= 0; i--)
    {
        const Found *f = &found[i];

        if (stamps[f->index].glyph == 0 || stamps[f->index].seq != f->seq) continue;
        dark = stamps[f->index];
        dark.table = table;
        for (y = f->y0; y < f->y1; y++)
            for (x = f->x0; x < f->x1; x++)
            {
                int k = y * CELL + x;
                dark.bg[k] = table[dark.bg[k]];
                dark.post[k] = table[dark.post[k]];
                dark.dark[k]++;
            }
        push_stamp(&dark);
    }
    SDL_UnlockMutex(lock);
}

/* ---- 重编译代码的入口 ---- */

int32_t CCALL CN_Advance(const uint8_t *font)
{
    return (word_at(font + 2) > 8) ? 17 : 9;
}

static uint8_t shade_color(uint32_t ink, int shade)
{
    return loc_13F782[(ink & 0xff) * 7 + shade];
}

int32_t CCALL CN_Char(OPM_Struct *opm, int32_t x, int32_t y, const uint8_t *font, uint32_t lead, uint32_t trail, uint32_t ink, uint32_t shadow)
{
    static Stamp s;
    int big = word_at(font + 2) > 8, em = big ? 16 : 9;
    int pass, lx, ly, sx, sy;
    const uint8_t *blob;

    memset(&s, 0, offsetof(Stamp, bg));
    s.style = font >= loc_13F691;
    s.bold = word_at(font + 6) > 1 && !big;
    s.top = big;
    s.glyph = cjk_offset(s.style, big, (lead - 0xa1) * 94 + (trail - 0xa1));
    s.ink = ink;
    s.shadow = shadow;
    blob = glyph_blob(s.glyph);
    y += (int16_t) loc_1892A8 - word_at(font + 10);

    if (blob != NULL && place(&s, opm, x, y, em + 1, em + 1))
    {
        SDL_LockMutex(lock);
        grab(&s, s.bg);
        for (pass = (shadow == NO_SHADOW); pass < 2; pass++)
            for (ly = 0; ly < em; ly++)
                for (lx = 0; lx < em; lx++)
                {
                    int sum = 0, px = lx + !pass, py = ly + !pass;
                    if (px < s.x0 || px >= s.x1 || py < s.y0 || py >= s.y1) continue;
                    for (sy = 0; sy < CN_SCALE; sy++)
                        for (sx = 0; sx < CN_SCALE; sx++)
                            sum += coverage(blob, lx * CN_SCALE + sx, ly * CN_SCALE + sy, 0);
                    if (sum >= 60)
                        s.addr[py * s.stride + px] = shade_color(pass ? ink : shadow, row_shade[s.style][ly * CN_SCALE * 9 / em]);
                }
        grab(&s, s.post);
        push_stamp(&s);
        opm->flags |= BBOPM_MODIFIED;
        SDL_UnlockMutex(lock);
    }
    return CN_Advance(font);
}

static Stamp pending;
static int pending_ok;

void CCALL CN_GlyphBegin(OPM_Struct *opm, int32_t x, int32_t y, const uint8_t *font, uint32_t glyph, uint32_t ink, uint32_t shadow)
{
    int w = word_at(font), h = word_at(font + 2), size, code;
    const uint8_t *map = (const uint8_t *) (uintptr_t) *(const uint32_t *) (font + 0x12);

    pending_ok = 0;
    if (font_file == NULL) return;
    for (code = 0x21; code < 0x7f; code++) if (map[code - 0x20] == glyph) break;
    memset(&pending, 0, offsetof(Stamp, bg));
    size = (h == 8) ? 0 : (w == 8) ? 1 : 2;
    pending.style = font >= loc_13F691;
    pending.bold = word_at(font + 6) > 1 && size < 2;
    pending.top = size > 0;
    /* 没有清晰字形的字母保留原样，但也要记下来，免得被同一位置的旧记录改写 */
    pending.glyph = (code < 0x7f) ? font_file->latin[pending.style][size][code] : 0;
    if (glyph_blob(pending.glyph) == NULL) pending.glyph = 0;
    pending.ink = ink;
    pending.shadow = shadow;
    y += (int16_t) loc_1892A8 - word_at(font + 10);
    if (!place(&pending, opm, x, y, w + 2, h + 2)) return;
    SDL_LockMutex(lock);
    grab(&pending, pending.bg);
    pending_ok = 1;
    SDL_UnlockMutex(lock);
}

void CCALL CN_GlyphEnd(void)
{
    if (!pending_ok) return;
    SDL_LockMutex(lock);
    grab(&pending, pending.post);
    push_stamp(&pending);
    SDL_UnlockMutex(lock);
    pending_ok = 0;
}

/* 行首不能出现的标点，行尾不能出现的标点（游戏编码） */
static int closing(int c)
{
    static const uint8_t list[] =
        "\xa3\xac\xa1\xa3\xa1\xa2\xa3\xbb\xa3\xba\xa3\xbf\xa3\xa1\xa3\xa9\xa1\xb7\xa1\xb9\xa1\xbb\xa1\xbf\xa1\xb1\xa1\xaf\xa1\xad\xa1\xa4\xa1\xab\xa3\xa5";
    int i;
    if (c < 0x100) return c != 0 && strchr(",.;:!?)%'\"", c) != NULL;
    for (i = 0; list[i]; i += 2) if (((list[i] << 8) | list[i + 1]) == c) return 1;
    return 0;
}

static int opening(int c)
{
    static const uint8_t list[] = "\xa3\xa8\xa1\xb6\xa1\xb8\xa1\xba\xa1\xbe\xa1\xb0\xa1\xae";
    int i;
    if (c < 0x100) return c == '(';
    for (i = 0; list[i]; i += 2) if (((list[i] << 8) | list[i + 1]) == c) return 1;
    return 0;
}

/* line 到 end 已经超出一行，end 指向超出的那个字之后。返回换行位置；没有汉字时返回 0，按原版处理。 */
uint8_t * CCALL CN_Break(uint8_t *line, uint8_t *end)
{
    uint8_t *p = line, *token = NULL, *best = NULL, *last = NULL;
    int prev = 0, any = 0;

    while (p < end && *p)
    {
        uint8_t *start = p;
        int c = *p;

        if (c == '{')
        {
            if (token == NULL) token = p;
            while (p < end && *p && *p != '}') p++;
            if (p < end && *p) p++;
            continue;
        }
        if (is_double(c) && is_double(p[1]))
        {
            c = (c << 8) | p[1];
            p += 2;
            any = 1;
        }
        else p++;

        last = token ? token : start;
        if (prev && last > line)
        {
            if (c == ' ') best = last;
            else if ((c > 0xff || prev > 0xff || prev == '-' || prev == '/') && prev != ' ' && c != '_' && prev != '_' && !closing(c) && !opening(prev)) best = last;
            else if (prev == ' ' && best == NULL) best = last;
        }
        prev = c;
        token = NULL;
    }
    if (!any) return NULL;
    if (best == NULL) best = last;
    return (best != NULL && best > line) ? best : NULL;
}

const char * CCALL CN_Alias(const char *word)
{
    int i;
    for (i = 0; i < alias_count; i++)
        if (SDL_strcasecmp(aliases[i].en, word) == 0) return aliases[i].zh;
    return word;
}

/* 文本开头到 length 处最后一个字占几个字节 */
static int last_width(const uint8_t *text, uint32_t length)
{
    uint32_t i = 0, width = 0;
    while (i < length)
    {
        width = (is_double(text[i]) && i + 1 < length) ? 2 : 1;
        i += width;
    }
    return width;
}

/* 输入框结构：+0x1a 最大长度，+0x1c 缓冲区，+0x20 当前长度 */
void CCALL CN_Backspace(uint8_t *widget)
{
    uint8_t *text = *(uint8_t **) (widget + 0x1c);
    uint16_t *length = (uint16_t *) (widget + 0x20);
    *length -= last_width(text, *length);
}

/* 键盘逐字节送来文字。首字节先留着，等第二个字节到了再一起放进去。 */
uint32_t CCALL CN_InputFits(uint8_t *widget, uint32_t byte)
{
    static uint8_t lead;
    uint8_t *text = *(uint8_t **) (widget + 0x1c);
    uint16_t *length = (uint16_t *) (widget + 0x20);
    uint16_t limit = *(uint16_t *) (widget + 0x1a);

    if (!is_double(byte))
    {
        lead = 0;
        return *length < limit;
    }
    if (lead == 0)
    {
        lead = byte;
        return 0;
    }
    if (*length + 2 > limit)
    {
        lead = 0;
        return 0;
    }
    text[(*length)++] = lead;
    lead = 0;
    return 1;
}

int CN_FromUTF8(const char *text, uint8_t *out, int size)
{
    const uint8_t *p = (const uint8_t *) text;
    int n = 0, slot;

    while (*p)
    {
        uint32_t c = *p++;
        if (c >= 0xf0) { while ((*p & 0xc0) == 0x80) p++; continue; }
        if (c >= 0xe0 && p[0] && p[1]) { c = ((c & 15) << 12) | ((p[0] & 63) << 6) | (p[1] & 63); p += 2; }
        else if (c >= 0xc0 && p[0]) { c = ((c & 31) << 6) | (p[0] & 63); p++; }
        if (c < 0x80)
        {
            if (c >= 0x20 && c != '{' && c != '}' && n + 1 <= size) out[n++] = c;
            continue;
        }
        if (font_file == NULL) continue;
        for (slot = 0; slot < SLOTS; slot++) if (font_file->unicode[slot] == c) break;
        if (slot < SLOTS && n + 2 <= size)
        {
            out[n++] = 0xa1 + slot / 94;
            out[n++] = 0xa1 + slot % 94;
        }
    }
    return n;
}

/* ---- 画布 ---- */

void CN_NewSurface(uint8_t *buffer, int width, int height)
{
    int i;
    if (width != 360 || height < 240) return;
    for (i = 0; i < MAX_SURFACES; i++) if (surfaces[i].buffer == buffer) { surfaces[i].height = height; return; }
    for (i = 0; i < MAX_SURFACES && surfaces[surface_next].buffer != NULL; i++) surface_next = (surface_next + 1) % MAX_SURFACES;
    surfaces[surface_next].buffer = buffer;
    surfaces[surface_next].height = height;
    surface_next = (surface_next + 1) % MAX_SURFACES;
}

void CN_DeleteSurface(uint8_t *buffer, unsigned int size)
{
    int i;
    if (stamps == NULL) return;
    SDL_LockMutex(lock);
    for (i = 0; i < MAX_SURFACES; i++) if (surfaces[i].buffer == buffer) surfaces[i].buffer = NULL;
    for (i = 0; i < MAX_STAMPS; i++)
        if (stamps[i].live && stamps[i].addr + 2 * stamps[i].stride >= buffer && stamps[i].addr < buffer + size) unlink_stamp(i);
    SDL_UnlockMutex(lock);
}

#define MAX_MOVES 2048
static Stamp *moves;
static int move_count;

/* 复制画面前：找出来源区域里仍然有效的占位字，算好它们在目标里的位置 */
void CN_CopyBegin(uint8_t *src, int src_stride, uint8_t *dst, int dst_stride, int width, int height)
{
    Found *found;
    int i, count;

    move_count = 0;
    if (stamps == NULL || sequence == 0 || width <= 0 || height <= 0) return;
    /* 存到临时缓冲区的背景以后会原样放回，原记录仍然有效 */
    if (main_surface(src, src_stride) >= 0 && main_surface(dst, dst_stride) < 0) return;
    {
        uintptr_t page = ((uintptr_t) src - CELL * src_stride - CELL) >> 12, last = ((uintptr_t) src + (ptrdiff_t) height * src_stride) >> 12;
        while (page <= last && pages[page] == 0) page++;
        if (page > last) return;
    }
    if (moves == NULL) moves = (Stamp *) malloc(MAX_MOVES * sizeof(Stamp));
    if (moves == NULL) return;

    SDL_LockMutex(lock);
    count = find_visible(src, src_stride, width, height, &found);
    for (i = 0; i < count && move_count < MAX_MOVES; i++)
    {
        Stamp *m = &moves[move_count++];

        *m = stamps[found[i].index];
        m->x0 = found[i].x0;
        m->y0 = found[i].y0;
        m->x1 = found[i].x1;
        m->y1 = found[i].y1;
        m->addr = dst + (ptrdiff_t) found[i].row * dst_stride + found[i].col;
        m->stride = dst_stride;
    }
    SDL_UnlockMutex(lock);
}

static int by_sequence(const void *a, const void *b)
{
    int32_t d = (int32_t) (((const Stamp *) a)->seq - ((const Stamp *) b)->seq);
    return (d > 0) - (d < 0);
}

void CN_CopyEnd(void)
{
    int i;
    if (move_count == 0) return;
    SDL_LockMutex(lock);
    qsort(moves, move_count, sizeof(Stamp), by_sequence);
    for (i = 0; i < move_count; i++)
    {
        int x, y;
        Stamp *m = &moves[i];
        for (y = m->y0; y < m->y1; y++)
            for (x = m->x0; x < m->x1; x++)
            {
                int k = y * CELL + x;
                uint8_t now = m->addr[y * m->stride + x];
                /* 透明复制时没写进去的点，画前画后都是目标原有的像素 */
                if (now != m->post[k]) m->bg[k] = now;
                m->post[k] = now;
            }
        push_stamp(m);
    }
    move_count = 0;
    SDL_UnlockMutex(lock);
}

/* ---- 显示 ---- */

static void blend(uint32_t *dst, uint32_t color, int alpha)
{
    uint32_t old = *dst;
    int old_a = old >> 24, a = alpha + old_a * (255 - alpha) / 255, shift;
    uint32_t out;

    if (alpha <= 0) return;
    out = (uint32_t) a << 24;
    for (shift = 0; shift < 24; shift += 8)
    {
        int c = (color >> shift) & 255, o = (old >> shift) & 255;
        int v = (c * alpha + o * old_a * (255 - alpha) / 255) / a;
        out |= (uint32_t) v << shift;
    }
    *dst = out;
}

static void draw_stamp(const Stamp *s, const uint8_t *ok, int px, int py, uint32_t *layer, const uint32_t *palette)
{
    const uint8_t *blob = glyph_blob(s->glyph);
    int pass, x, y, bold = s->bold ? 2 : 0, offset = s->top ? 4 : 3;
    int width = s->w * CN_SCALE, height = s->h * CN_SCALE;

    if (blob == NULL) return;
    for (pass = (s->shadow == NO_SHADOW); pass < 2; pass++)
        for (y = 0; y < height; y++)
        {
            int ly = y / CN_SCALE, gy = pass ? y : y - offset, shade;
            uint8_t index;

            if (ly < s->y0 || ly >= s->y1 || gy < 0) continue;
            shade = row_shade[s->style][s->top ? gy / 2 : gy];
            index = shade_color(pass ? s->ink : s->shadow, shade);
            for (x = s->x0 * CN_SCALE; x < s->x1 * CN_SCALE && x < width; x++)
            {
                int v, n, k = ly * CELL + x / CN_SCALE;
                uint8_t color = index;
                if (!ok[k]) continue;
                v = coverage(blob, pass ? x : x - offset, gy, bold);
                for (n = s->dark[k]; n > 0; n--) color = s->table[color];
                if (v) blend(&layer[(py * CN_SCALE + y) * CN_LAYER_WIDTH + px * CN_SCALE + x], palette[color], v * 17);
            }
        }
}

typedef struct { uint32_t seq; int index, x, y, shown; uint8_t ok[CELL * CELL]; } Visible;

static int newest_first(const void *a, const void *b)
{
    int32_t d = (int32_t) (((const Visible *) b)->seq - ((const Visible *) a)->seq);
    return (d > 0) - (d < 0);
}

#if defined(CN_AUTOTEST)
/* 画面上现有的文字，供自动测试读取。serial 为奇数时正在改写。 */
volatile struct { uint32_t serial, count; struct { int16_t x, y, w, h, ink, dark; uint32_t glyph, seq; } item[4096]; } CN_Shown;

Stamp *CN_Stamps;               /* 全部记录，查文字残影时用 */

static void list_shown(const Visible *list, int count)
{
    int i, k, n = 0;

    CN_Stamps = stamps;
    CN_Shown.serial++;
    for (i = count - 1; i >= 0 && n < 4096; i--)
    {
        const Stamp *s = &stamps[list[i].index];
        if (!list[i].shown) continue;
        CN_Shown.item[n].x = list[i].x;
        CN_Shown.item[n].y = list[i].y;
        CN_Shown.item[n].w = s->w;
        CN_Shown.item[n].h = s->h;
        CN_Shown.item[n].ink = s->ink;
        CN_Shown.item[n].dark = 0;
        for (k = 0; k < CELL * CELL; k++) if (s->dark[k]) CN_Shown.item[n].dark = 1;
        CN_Shown.item[n].glyph = s->glyph;
        CN_Shown.item[n++].seq = s->seq;
    }
    CN_Shown.count = n;
    CN_Shown.serial++;
}
#endif

int CN_Compose(const uint8_t *framebuffer, uint8_t *screen, uint32_t *layer, const uint32_t *palette)
{
    static Visible *list;
    static uint8_t kept[360 * 240];     /* 已确认是原样保留的字母，旧记录不得改动 */
    static int drawn;
    int i, count = 0, any = 0;

    memcpy(screen, framebuffer, 360 * 240);
    if (drawn) memset(layer, 0, CN_LAYER_WIDTH * CN_LAYER_HEIGHT * 4);
    drawn = 0;
    if (stamps == NULL || font_file == NULL) return 0;
    if (list == NULL) list = (Visible *) malloc(MAX_STAMPS * sizeof(Visible));
    if (list == NULL) return 0;

    SDL_LockMutex(lock);
    frames++;
    for (i = 0; i < MAX_STAMPS; i++)
    {
        Stamp *s = &stamps[i];
        int surface;
        ptrdiff_t delta;

        if (!s->live || s->stride != 360) continue;
        surface = main_surface(s->addr + s->y0 * 360 + s->x0, 360);
        if (surface < 0) continue;
        delta = s->addr + s->y0 * 360 + s->x0 - surfaces[surface].buffer;
        if (delta < 0) continue;
        list[count].seq = s->seq;
        list[count].index = i;
        list[count].x = (int) (delta % 360) - s->x0;
        list[count].y = (int) (delta / 360) - s->y0;
        if (list[count].x + s->x1 > 360 || list[count].y + s->y1 > 240) continue;
        count++;
    }
    qsort(list, count, sizeof(Visible), newest_first);
    memset(kept, 0, sizeof(kept));

    /* 从最新的字开始逐层揭掉占位像素 */
    for (i = 0; i < count; i++)
    {
        Visible *v = &list[i];
        Stamp *s = &stamps[v->index];
        int x, y;
        Match match = { 0 };

        v->shown = 0;
        for (y = s->y0; y < s->y1; y++)
        {
            int at = (v->y + y) * 360 + v->x;
            for (x = s->x0; x < s->x1; x++)
            {
                int k = y * CELL + x;
                v->ok[k] = screen[at + x] == s->post[k] && !kept[at + x];
                match_pixel(&match, s, k, v->ok[k]);
            }
        }
        if (!still_there(&match) || !back_again(s, &match)) continue;
        s->seen = frames;
        if (match.ink_hit * 100 / match.ink > s->best_ink) s->best_ink = (uint8_t) (match.ink_hit * 100 / match.ink);
        if (match.back > 0 && match.back_hit * 100 / match.back > s->best_back) s->best_back = (uint8_t) (match.back_hit * 100 / match.back);
        if (s->glyph == 0)
        {
            for (y = s->y0; y < s->y1; y++)
                for (x = s->x0; x < s->x1; x++)
                    if (v->ok[y * CELL + x] && s->post[y * CELL + x] != s->bg[y * CELL + x]) kept[(v->y + y) * 360 + v->x + x] = 1;
            continue;
        }
        v->shown = 1;
        for (y = s->y0; y < s->y1; y++)
        {
            uint8_t *row = screen + (v->y + y) * 360 + v->x;
            for (x = s->x0; x < s->x1; x++) if (v->ok[y * CELL + x]) row[x] = s->bg[y * CELL + x];
        }
    }
    for (i = count - 1; i >= 0; i--)
        if (list[i].shown)
        {
            draw_stamp(&stamps[list[i].index], list[i].ok, list[i].x, list[i].y, layer, palette);
            any = 1;
        }
#if defined(CN_AUTOTEST)
    list_shown(list, count);
#endif
    SDL_UnlockMutex(lock);
    drawn = any;
    return any;
}

/* 自动测试：窗口保持隐藏，从 test.cmd 逐行读取操作并截图，不占用真正的鼠标和键盘。
 * 只在带 CN_AUTOTEST 编译时有内容，发布的程序不包含。
 * 坐标用游戏画面的 360x240。命令：
 *   move x y | down l|r | up l|r | click x y | rclick x y | key 键名 | hold 键名 | release 键名 | text 文字 | wait 毫秒
 *   shot 名字 | speed 倍数 | walk | face 朝向 | quit
 * walk 按 flow.bin 里每格的方向走到终点，走不动或换了地图就停；face 在第一人称视角里转到 0 至 16383 的朝向。 */
#if defined(CN_AUTOTEST)
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "Game_defs.h"
#include "Game_vars.h"
#include "cn_text.h"

static char shot[128];
static uint32_t next_time, shot_time;
static long offset;
static int pointer_x, pointer_y, buttons;

static int device_x(int x) { return Picture_Position_UL_X + (x * 2 + 1) * (int) Picture_Width / 720; }
static int device_y(int y) { return Picture_Position_UL_Y + (y * 2 + 1) * (int) Picture_Height / 480; }

static void push_move(int x, int y)
{
    SDL_Event event;

    memset(&event, 0, sizeof(event));
    event.type = SDL_MOUSEMOTION;
    event.motion.x = device_x(x);
    event.motion.y = device_y(y);
    event.motion.xrel = event.motion.x - device_x(pointer_x);
    event.motion.yrel = event.motion.y - device_y(pointer_y);
    event.motion.state = buttons;
    pointer_x = x;
    pointer_y = y;
    SDL_PushEvent(&event);
}

static void push_button(int right, int down)
{
    SDL_Event event;

    memset(&event, 0, sizeof(event));
    event.type = down ? SDL_MOUSEBUTTONDOWN : SDL_MOUSEBUTTONUP;
    event.button.button = right ? SDL_BUTTON_RIGHT : SDL_BUTTON_LEFT;
    event.button.state = down ? SDL_PRESSED : SDL_RELEASED;
    event.button.clicks = 1;
    event.button.x = device_x(pointer_x);
    event.button.y = device_y(pointer_y);
    if (down) buttons |= SDL_BUTTON(event.button.button);
    else buttons &= ~SDL_BUTTON(event.button.button);
    SDL_PushEvent(&event);
}

static void push_key(const char *name, int down)
{
    SDL_Event event;

    memset(&event, 0, sizeof(event));
    event.type = down ? SDL_KEYDOWN : SDL_KEYUP;
    event.key.state = down ? SDL_PRESSED : SDL_RELEASED;
    event.key.keysym.sym = SDL_GetKeyFromName(name);
    event.key.keysym.scancode = SDL_GetScancodeFromKey(event.key.keysym.sym);
    SDL_PushEvent(&event);
}

int CN_TestSpeed = 1;           /* 游戏时钟的倍数 */

/* 队伍位置：地图号、列、行、朝向，从 1 开始计数 */
extern uint16_t loc_153B32[];
/* 第一人称视角里的位置和朝向，都是 16.16 定点数：一格 256 或 512（看地图），一圈 16384，0 朝北，向左转增大 */
extern int32_t loc_14A480, loc_14A486, loc_14A48C;

static struct { int on, face, map, x, y, dir, off, bx, by, bdir; uint32_t moved; } walk;
static uint8_t flow[65538];     /* 列 + 行 * 256；0 终点，1 至 4 上右下左。最后两字节是第一人称地图的行数（俯视图为 0）和每格边长除以 128 */

/* 第一人称视角：朝下一格的中心转身、前进 */
static int walk_turn(int dir)
{
    static const char *const names[3] = { "Up", "Left", "Right" };
    static int held[3];
    int want[3] = { 0, 0, 0 }, turn = 0, i;

    if (dir)
    {
        double x = walk.x + (dir == 2) - (dir == 4) - 0.5, y = walk.y + (dir == 3) - (dir == 1) - 0.5;
        double size = 65536.0 * 128 * (flow[65537] ? flow[65537] : 4);
        /* 大地图的坐标会超过有符号数的范围 */
        double dx = x - (uint32_t) loc_14A480 / size, dy = y - (flow[65536] - (uint32_t) loc_14A486 / size);

        turn = dir > 4 ? walk.face : (int) (atan2(-dx, -dy) * 16384 / 6.283185307);
        turn = (turn - (loc_14A48C >> 16)) & 16383;
        if (turn > 8192) turn -= 16384;
        want[0] = dir <= 4 && abs(turn) < 1000;
        want[1] = turn > 250;
        want[2] = turn < -250;
    }
    for (i = 0; i < 3; i++) if (want[i] != held[i]) push_key(names[i], held[i] = want[i]);
    return abs(turn) <= 250;
}

static void walk_step(uint32_t now)
{
    static const char *const names[5] = { "", "Up", "Right", "Down", "Left" };
    int dir;

    if (!walk.on) return;
    if (walk.on == 2)
    {
        if (!walk_turn(5) && now - walk.moved < 4000) return;
        walk_turn(0);
        fprintf(stderr, "test: faced %d\n", loc_14A48C >> 16);
        walk.on = 0;
        return;
    }
    if (loc_153B32[1] != walk.x || loc_153B32[2] != walk.y)
    {
        /* 前方走不通时游戏会往旁边滑，来回滑几次就算卡住 */
        dir = walk.dir;
        if (dir && (loc_153B32[1] != walk.x + (dir == 2) - (dir == 4) || loc_153B32[2] != walk.y + (dir == 3) - (dir == 1)))
        {
            walk.off++;
            walk.bx = walk.x;
            walk.by = walk.y;
            walk.bdir = dir;
        }
        walk.x = loc_153B32[1];
        walk.y = loc_153B32[2];
        walk.moved = now;
    }
    dir = flow[(walk.x & 255) + (walk.y & 255) * 256];
    if (loc_153B32[0] != walk.map || dir == 0 || dir > 4 || walk.off > 5 || now - walk.moved > (flow[65536] ? 2500u : 700u))
    {
        if (flow[65536]) walk_turn(0);
        else if (walk.dir) push_key(names[walk.dir], 0);
        fprintf(stderr, "test: walked %d %d %d %s\n", loc_153B32[0], walk.off > 5 ? walk.bx : walk.x, walk.off > 5 ? walk.by : walk.y,
                loc_153B32[0] != walk.map ? "map" : dir == 0 ? "ok" : walk.off > 5 ? "loop" : "stuck");
        walk.on = walk.dir = 0;
    }
    else if (flow[65536]) walk_turn(dir);
    else if (dir != walk.dir)
    {
        if (walk.dir) push_key(names[walk.dir], 0);
        push_key(names[dir], 1);
        walk.dir = dir;
    }
}

/* 每次显示画面之前调用 */
void CN_TestPresent(void)
{
    char path[160];
    int width, height;
    SDL_Surface *picture;

    if (shot[0] == 0) return;
    SDL_GetRendererOutputSize(Game_Renderer, &width, &height);
    picture = SDL_CreateRGBSurfaceWithFormat(0, width, height, 32, SDL_PIXELFORMAT_ARGB8888);
    SDL_RenderReadPixels(Game_Renderer, NULL, SDL_PIXELFORMAT_ARGB8888, picture->pixels, picture->pitch);
    snprintf(path, sizeof(path), "shots/%s.bmp", shot);
    SDL_SaveBMP(picture, path);
    SDL_FreeSurface(picture);
    fprintf(stderr, "test: shot %s\n", shot);
    shot[0] = 0;
}

/* 在窗口线程里反复调用，每次最多执行一步 */
void CN_TestUpdate(void)
{
    static int step;            /* 点击和按键分几步完成 */
    static char line[256], word[16], rest[240];
    uint32_t now = SDL_GetTicks();
    int x = 0, y = 0, right;
    static FILE *commands;
    FILE *in;

    if (shot[0] != 0 && now - shot_time > 4000)
    {
        /* 播放影片时画面不经过这里，截不到就跳过 */
        fprintf(stderr, "test: missed %s\ntest: shot %s\n", shot, shot);
        shot[0] = 0;
    }
    walk_step(now);
    if (walk.on) return;
    if (Game_Window == NULL || shot[0] != 0 || (int32_t) (now - next_time) < 0) return;
    if (step == 0)
    {
        next_time = now + 5;
        /* 一直开着：每次重新打开都会被安全扫描拖慢近半秒 */
        if (commands == NULL) commands = fopen("test.cmd", "rb");
        if (commands == NULL) return;
        fseek(commands, offset, SEEK_SET);
        if (fgets(line, sizeof(line), commands) == NULL || strchr(line, '\n') == NULL) return;
        offset = ftell(commands);
        line[strcspn(line, "\r\n")] = 0;
        word[0] = rest[0] = 0;
        sscanf(line, "%15s %239[^\n]", word, rest);
    }
    now = SDL_GetTicks();
    next_time = now + 15;
    right = strcmp(word, "rclick") == 0 || rest[0] == 'r';
    if (strcmp(word, "move") == 0 && sscanf(rest, "%d %d", &x, &y) == 2) push_move(x, y);
    else if (strcmp(word, "down") == 0) push_button(right, 1);
    else if (strcmp(word, "up") == 0) push_button(right, 0);
    else if (strcmp(word, "click") == 0 || strcmp(word, "rclick") == 0)
    {
        if (step == 0)
        {
            sscanf(rest, "%d %d", &x, &y);
            push_move(x, y);
        }
        else push_button(right, step == 1);
        next_time = now + 60;
        step = (step + 1) % 3;
        if (step != 0) return;
    }
    else if (strcmp(word, "key") == 0)
    {
        push_key(rest, step == 0);
        next_time = now + 60;
        step = !step;
        if (step != 0) return;
    }
    else if (strcmp(word, "hold") == 0) push_key(rest, 1);
    else if (strcmp(word, "release") == 0) push_key(rest, 0);
    else if (strcmp(word, "speed") == 0) CN_TestSpeed = atoi(rest);
    else if (strcmp(word, "face") == 0)
    {
        walk.on = 2;
        walk.face = atoi(rest);
        walk.moved = now;
    }
    else if (strcmp(word, "walk") == 0)
    {
        in = fopen("flow.bin", "rb");
        if (in != NULL)
        {
            walk.on = fread(flow, 1, sizeof(flow), in) == sizeof(flow);
            fclose(in);
        }
        walk.map = loc_153B32[0];
        walk.x = walk.y = walk.dir = walk.off = 0;
        walk.moved = now;
    }
    else if (strcmp(word, "text") == 0)
    {
        SDL_Event event;

        memset(&event, 0, sizeof(event));
        event.type = SDL_TEXTINPUT;
        strncpy(event.text.text, rest, sizeof(event.text.text) - 1);
        SDL_PushEvent(&event);
    }
    else if (strcmp(word, "wait") == 0) next_time = now + atoi(rest);
    else if (strcmp(word, "shot") == 0)
    {
        shot_time = now;
        strncpy(shot, rest, sizeof(shot) - 1);
    }
    else if (strcmp(word, "quit") == 0)
    {
        SDL_Event event;

        memset(&event, 0, sizeof(event));
        event.type = SDL_QUIT;
        SDL_PushEvent(&event);
    }
    fprintf(stderr, "test: %s\n", line);
}
#endif

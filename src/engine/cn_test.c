/* 自动测试：窗口保持隐藏，从 test.cmd 逐行读取操作并截图，不占用真正的鼠标和键盘。
 * 只在带 CN_AUTOTEST 编译时有内容，发布的程序不包含。
 * 坐标用游戏画面的 360x240。命令：
 *   move x y | down l|r | up l|r | click x y | rclick x y | key 键名 | text 文字 | wait 毫秒 | shot 名字 | quit */
#if defined(CN_AUTOTEST)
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
    FILE *in;

    if (shot[0] != 0 && now - shot_time > 4000)
    {
        /* 播放影片时画面不经过这里，截不到就跳过 */
        fprintf(stderr, "test: missed %s\ntest: shot %s\n", shot, shot);
        shot[0] = 0;
    }
    if (Game_Window == NULL || shot[0] != 0 || (int32_t) (now - next_time) < 0) return;
    if (step == 0)
    {
        next_time = now + 50;
        in = fopen("test.cmd", "rb");
        if (in == NULL) return;
        fseek(in, offset, SEEK_SET);
        if (fgets(line, sizeof(line), in) == NULL || strchr(line, '\n') == NULL)
        {
            fclose(in);
            return;
        }
        offset = ftell(in);
        fclose(in);
        line[strcspn(line, "\r\n")] = 0;
        word[0] = rest[0] = 0;
        sscanf(line, "%15s %239[^\n]", word, rest);
    }
    now = SDL_GetTicks();
    next_time = now + 80;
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
        next_time = now + 150;
        step = (step + 1) % 3;
        if (step != 0) return;
    }
    else if (strcmp(word, "key") == 0)
    {
        push_key(rest, step == 0);
        step = !step;
        if (step != 0) return;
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

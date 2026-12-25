/* 在指定的游戏文件夹里依次执行原版开头的三项检查，不打开游戏。
 * 用法：startup.exe <游戏文件夹>，全部通过时返回 0。 */
#include <direct.h>
#include <stdio.h>
#include <SDL.h>
#include "virtualfs.h"
#undef main

extern void loc_22D7F(void);
extern void loc_22E88(void);
extern void loc_22F38(void);

static int check(const char *name, void (*entry)(void))
{
    unsigned short result;

    __asm {
        pushad
        cld
        mov eax, entry
        call eax
        mov result, ax
        popad
    }
    printf("%s: %s\n", name, result ? "ok" : "failed");
    fflush(stdout);
    return result != 0;
}

int main(int argc, char **argv)
{
    int passed;

    if (argc != 2 || _chdir(argv[1]) != 0 || vfs_init(1) != 0) return 2;
    passed = check("game folder", loc_22D7F);
    passed &= check("SOURCE_PATH", loc_22E88);
    passed &= check("disc", loc_22F38);
    return !passed;
}

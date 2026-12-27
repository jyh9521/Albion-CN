/* 运行记录：把程序原本写到控制台的信息存进 runlog.txt，崩溃时记下位置并弹窗说明。 */
#include <stdio.h>
#include <wchar.h>
#include "cn_text.h"

/* 战斗图像位用完时记一笔。sprite 是怪物原来的图像，used 是已占用的个数 */
void CN_SpritesFull(const void *sprite, uint32_t used)
{
    fprintf(stderr, "battle sprites full: sprite %p, used %u\n", sprite, (unsigned)(used & 0xffff));
}

#if defined(_WIN32)
#define WIN32_LEAN_AND_MEAN
#include <windows.h>

static LONG WINAPI CN_Crashed(EXCEPTION_POINTERS *info)
{
    static LONG entered;
    const CONTEXT *c = info->ContextRecord;
    const EXCEPTION_RECORD *r = info->ExceptionRecord;
    uint32_t stack[64];
    SIZE_T got = 0;
    int i;

    if (InterlockedExchange(&entered, 1)) return EXCEPTION_EXECUTE_HANDLER;
    fprintf(stderr, "\ncrash %08lx at %p, thread %lu\n", r->ExceptionCode, r->ExceptionAddress, GetCurrentThreadId());
    for (i = 0; i < (int)r->NumberParameters; i++) fprintf(stderr, "param %08lx\n", (unsigned long)r->ExceptionInformation[i]);
    fprintf(stderr, "eax %08lx ebx %08lx ecx %08lx edx %08lx esi %08lx edi %08lx ebp %08lx esp %08lx\n",
            c->Eax, c->Ebx, c->Ecx, c->Edx, c->Esi, c->Edi, c->Ebp, c->Esp);
    fprintf(stderr, "SDL2 %p SDL2_mixer %p\n", (void *)GetModuleHandleA("SDL2.dll"), (void *)GetModuleHandleA("SDL2_mixer.dll"));
    ReadProcessMemory(GetCurrentProcess(), (const void *)c->Esp, stack, sizeof(stack), &got);
    for (i = 0; i < (int)(got / 4); i++) fprintf(stderr, "%08x%c", stack[i], i % 8 == 7 ? '\n' : ' ');
    fflush(stderr);
#if !defined(CN_AUTOTEST)
    MessageBoxW(NULL, L"游戏意外停止。\n请把游戏文件夹里的 runlog.txt 发给汉化作者。", L"阿尔比恩", MB_OK | MB_ICONERROR);
#endif
    return EXCEPTION_EXECUTE_HANDLER;
}

void CN_LogStart(void)
{
    /* 从别的目录启动时，切到程序所在目录再找游戏文件 */
    if (GetFileAttributesA("SETUP.INI") == INVALID_FILE_ATTRIBUTES)
    {
        WCHAR path[MAX_PATH], *slash;
        DWORD length = GetModuleFileNameW(NULL, path, MAX_PATH);

        if (length > 0 && length < MAX_PATH && (slash = wcsrchr(path, L'\\')) != NULL)
        {
            *slash = 0;
            SetCurrentDirectoryW(path);
        }
    }

    /* 从控制台带重定向启动时保留原来的输出 */
    if (GetStdHandle(STD_ERROR_HANDLE) == NULL || GetFileType(GetStdHandle(STD_ERROR_HANDLE)) == FILE_TYPE_UNKNOWN)
    {
        remove("runlog.txt");
        if (freopen("runlog.txt", "a", stderr) != NULL) setvbuf(stderr, NULL, _IONBF, 0);
        if (freopen("runlog.txt", "a", stdout) != NULL) setvbuf(stdout, NULL, _IONBF, 0);
    }
    SetUnhandledExceptionFilter(CN_Crashed);
}

void CN_LogFailure(int code)
{
    fprintf(stderr, "stopped before the window opened, code %d\n", code);
    fflush(stderr);
    MessageBoxW(NULL, L"游戏没有启动成功。\n原因记在游戏文件夹里的 runlog.txt。", L"阿尔比恩", MB_OK | MB_ICONERROR);
}
#else
void CN_LogStart(void) {}
void CN_LogFailure(int code) { fprintf(stderr, "stopped before the window opened, code %d\n", code); }
#endif

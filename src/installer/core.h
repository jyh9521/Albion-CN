// 查找 GOG 版、生成中文版文件夹、更新和卸载。这里没有界面。
#pragma once
#include <windows.h>
#include <functional>
#include <string>
#include <vector>

using Bytes = std::vector<BYTE>;

enum class State {
    NoGame,      // 没有选目录，或者目录里没有 game.gog
    New,         // 目标文件夹不存在或是空的，可以安装
    Installed,   // 已装有这个版本
    Older,       // 已装有其他版本，可以更新
    Broken,      // 上次没有装完，或者有文件缺失、被改动
    Occupied,    // 目标文件夹里有其他东西
    BadPlace,    // 目标在 GOG 目录、Program Files 或 Windows 目录里
};

enum class Result { Ok, Running, Denied, Unsupported, BadTarget, Space, Failed };

struct Outcome {
    Result result = Result::Ok;
    DWORD error = 0;
    int kept = 0;           // 卸载时留下的、被改动过的文件数
    bool saves = false;     // 卸载后文件夹里还有存档
};

using Progress = std::function<void(int percent)>;

Bytes Resource(int id);
std::wstring FindGame();
std::wstring FindTarget(const std::wstring& game);  // 上次安装的位置，没有就给出建议的位置
bool IsGame(const std::wstring& folder);
bool IsInstalled(const std::wstring& folder);       // 文件夹里有可以卸载的汉化
State Inspect(const std::wstring& game, const std::wstring& target);
Outcome Install(const std::wstring& game, const std::wstring& target, const Progress& progress);
Outcome Uninstall(const std::wstring& target);
void Remember(const std::wstring& target);          // 空字符串表示忘掉
bool HasShortcuts(const std::wstring& target);
void SetShortcuts(const std::wstring& target, bool on);

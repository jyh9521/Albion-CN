#include "core.h"
#include "resource.h"
#include "smacker.h"
#include <bcrypt.h>
#include <compressapi.h>
#include <msdelta.h>
#include <shlobj.h>
#include <algorithm>
#include <cstring>
#include <map>

namespace {

const wchar_t GAME_KEY[] = L"SOFTWARE\\GOG.com\\Games\\1436955815";
const wchar_t OWN_KEY[] = L"Software\\Albion-CN";
const wchar_t MARK[] = L"albion-cn.txt";   // 记录装了哪些文件，卸载和更新时用
const wchar_t PROGRAM[] = L"SR-Main.exe";
const wchar_t TEMP[] = L".albion-cn.tmp";
const wchar_t LINK[] = L"阿尔比恩.lnk";
const size_t HASH = 32;

std::wstring Join(const std::wstring& folder, const std::wstring& name) { return folder + L"\\" + name; }

std::wstring Wide(const std::string& s) {
    int n = MultiByteToWideChar(CP_UTF8, 0, s.data(), static_cast<int>(s.size()), nullptr, 0);
    std::wstring out(n, 0);
    MultiByteToWideChar(CP_UTF8, 0, s.data(), static_cast<int>(s.size()), &out[0], n);
    return out;
}

bool Exists(const std::wstring& path) {
    DWORD a = GetFileAttributesW(path.c_str());
    return a != INVALID_FILE_ATTRIBUTES && !(a & FILE_ATTRIBUTE_DIRECTORY);
}
bool IsFolder(const std::wstring& path) {
    DWORD a = GetFileAttributesW(path.c_str());
    return a != INVALID_FILE_ATTRIBUTES && (a & FILE_ATTRIBUTE_DIRECTORY);
}

struct Handle {
    HANDLE h;
    explicit Handle(HANDLE handle) : h(handle) {}
    Handle(const Handle&) = delete;
    Handle& operator=(const Handle&) = delete;
    ~Handle() {
        if (Ok()) CloseHandle(h);
    }
    bool Ok() const { return h != INVALID_HANDLE_VALUE; }
};

HANDLE OpenRead(const std::wstring& path) {
    return CreateFileW(path.c_str(), GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_DELETE, nullptr, OPEN_EXISTING, 0, nullptr);
}

bool Read(const std::wstring& path, Bytes& out) {
    Handle f(OpenRead(path));
    LARGE_INTEGER size;
    if (!f.Ok() || !GetFileSizeEx(f.h, &size) || size.QuadPart > (256 << 20)) return false;
    out.resize(static_cast<size_t>(size.QuadPart));
    DWORD done = 0;
    return out.empty() || (ReadFile(f.h, out.data(), static_cast<DWORD>(out.size()), &done, nullptr) && done == out.size());
}

std::string Digest(const Bytes& data) {
    BYTE hash[HASH];
    static BCRYPT_ALG_HANDLE alg = nullptr;
    if (!alg && BCryptOpenAlgorithmProvider(&alg, BCRYPT_SHA256_ALGORITHM, nullptr, 0) < 0) return {};
    if (BCryptHash(alg, nullptr, 0, const_cast<PUCHAR>(data.data()), static_cast<ULONG>(data.size()), hash, HASH) < 0) return {};
    std::string out;
    for (BYTE b : hash) out += "0123456789abcdef"[b >> 4], out += "0123456789abcdef"[b & 15];
    return out;
}

DWORD U32(const BYTE* p) {
    DWORD v;
    memcpy(&v, p, 4);
    return v;
}

// ---- 安装包 ----

struct Part {
    char kind;          // c 原样取自光盘；d 光盘文件加差异；v 视频加差异；n 安装包自带；k 自带，但已有时不覆盖
    size_t size, offset, length;
    std::string hash;   // 生成结果的 SHA-256
    std::wstring target, source;
};

struct Package {
    std::string version;
    std::vector<Part> parts;
    size_t total = 0;
};

std::vector<std::string> Split(const std::string& text, char by) {
    std::vector<std::string> out;
    for (size_t at = 0; at < text.size();) {
        size_t end = (std::min)(text.find(by, at), text.size());
        out.push_back(text.substr(at, end - at));
        at = end + 1;
    }
    return out;
}

const Package& Contents() {
    static const Package package = [] {
        Package p;
        Bytes raw = Resource(IDR_INDEX);
        auto lines = Split(std::string(raw.begin(), raw.end()), '\n');
        p.version = lines.at(0);
        for (size_t i = 1; i < lines.size(); i++) {
            auto f = Split(lines[i], '\t');
            Part part = {f.at(0)[0], std::stoul(f.at(1)), std::stoul(f.at(3)), std::stoul(f.at(4)), f.at(2), Wide(f.at(5)),
                         f.size() > 6 ? Wide(f[6]) : L""};
            p.total += part.size;
            p.parts.push_back(part);
        }
        return p;
    }();
    return package;
}

bool Unpack(Bytes& out) {
    Bytes raw = Resource(IDR_DATA);
    DECOMPRESSOR_HANDLE d = nullptr;
    if (!CreateDecompressor(COMPRESS_ALGORITHM_LZMS, nullptr, &d)) return false;
    SIZE_T size = 0, done = 0;
    Decompress(d, raw.data(), raw.size(), nullptr, 0, &size);
    bool ok = size > 0 && size < (512u << 20);
    if (ok) {
        out.resize(size);
        ok = Decompress(d, raw.data(), raw.size(), out.data(), size, &done) && done == size;
    }
    CloseDecompressor(d);
    return ok;
}

// ---- 光盘映像（MODE2/2352，ISO 9660） ----

struct Disc {
    static const DWORD SECTOR = 2352, OFFSET = 24, DATA = 2048;
    Handle file;
    std::map<std::wstring, std::pair<DWORD, DWORD>> files;

    explicit Disc(const std::wstring& path) : file(OpenRead(path)) {
        Bytes volume;
        if (!file.Ok() || !Extent(16, DATA, volume) || memcmp(volume.data(), "\1CD001", 6)) return;
        Walk(U32(&volume[158]), U32(&volume[166]), L"", 0);
    }
    bool Extent(DWORD start, DWORD size, Bytes& out) {
        if (size > (256u << 20)) return false;
        DWORD count = (size + DATA - 1) / DATA, done = 0;
        LARGE_INTEGER at;
        at.QuadPart = static_cast<LONGLONG>(start) * SECTOR;
        Bytes raw(static_cast<size_t>(count) * SECTOR);
        if (!SetFilePointerEx(file.h, at, nullptr, FILE_BEGIN) ||
            !ReadFile(file.h, raw.data(), static_cast<DWORD>(raw.size()), &done, nullptr) || done != raw.size())
            return false;
        out.resize(static_cast<size_t>(count) * DATA);
        for (DWORD i = 0; i < count; i++) memcpy(&out[static_cast<size_t>(i) * DATA], &raw[static_cast<size_t>(i) * SECTOR + OFFSET], DATA);
        out.resize(size);
        return true;
    }
    void Walk(DWORD start, DWORD size, const std::wstring& prefix, int depth) {
        Bytes d;
        if (depth > 8 || !Extent(start, size, d)) return;
        for (size_t at = 0; at + 34 <= d.size();) {
            size_t length = d[at];
            if (!length) {
                at = (at / DATA + 1) * DATA;
                continue;
            }
            size_t name_size = d[at + 32];
            if (length < 34 || at + length > d.size() || 33 + name_size > length) return;
            std::string name(d.begin() + at + 33, d.begin() + at + 33 + name_size);
            DWORD first = U32(&d[at + 2]), bytes = U32(&d[at + 10]);
            bool folder = d[at + 25] & 2;
            at += length;
            if (name_size == 1 && static_cast<BYTE>(name[0]) < 2) continue;
            name = name.substr(0, name.find(';'));
            while (!name.empty() && name.back() == '.') name.pop_back();
            std::wstring path = prefix + Wide(name);
            if (folder) Walk(first, bytes, path + L"/", depth + 1);
            else files[path] = {first, bytes};
        }
    }
    bool Get(const std::wstring& path, Bytes& out) {
        auto found = files.find(path);
        return found != files.end() && Extent(found->second.first, found->second.second, out);
    }
};

bool Patch(const Bytes& source, const Bytes& delta, Bytes& out) {
    DELTA_INPUT a = {}, b = {};
    a.lpcStart = source.data(), a.uSize = source.size();
    b.lpcStart = delta.data(), b.uSize = delta.size();
    DELTA_OUTPUT o = {};
    if (!ApplyDeltaB(DELTA_APPLY_FLAG_ALLOW_PA19, a, b, &o)) return false;
    auto* p = static_cast<BYTE*>(o.lpStart);
    out.assign(p, p + o.uSize);
    DeltaFree(o.lpStart);
    return true;
}

// ---- 安装记录 ----

struct Mark {
    bool found = false, complete = false;
    std::string version;
    std::vector<std::pair<std::string, std::wstring>> files;  // 校验值（- 表示设置文件）、路径
};

bool SafeName(const std::wstring& name) {
    if (name.empty() || name[0] == L'\\' || name.find(L':') != std::wstring::npos || name.find(L'/') != std::wstring::npos) return false;
    return (L"\\" + name + L"\\").find(L"\\..\\") == std::wstring::npos;
}

Mark ReadMark(const std::wstring& folder) {
    Mark m;
    Bytes raw;
    if (!Read(Join(folder, MARK), raw)) return m;
    auto lines = Split(std::string(raw.begin(), raw.end()), '\n');
    if (lines.size() < 2 || lines[0].compare(0, 10, "Albion-CN ")) return m;
    m.found = true;
    m.version = lines[0].substr(10);
    m.complete = lines[1] == "complete";
    for (size_t i = 2; i < lines.size(); i++) {
        size_t gap = lines[i].find(' ');
        if (gap == std::string::npos) continue;
        std::wstring name = Wide(lines[i].substr(gap + 1));
        if (SafeName(name)) m.files.push_back({lines[i].substr(0, gap), name});
    }
    return m;
}

std::string Narrow(const std::wstring& s) {
    int n = WideCharToMultiByte(CP_UTF8, 0, s.data(), static_cast<int>(s.size()), nullptr, 0, nullptr, nullptr);
    std::string out(n, 0);
    WideCharToMultiByte(CP_UTF8, 0, s.data(), static_cast<int>(s.size()), &out[0], n, nullptr, nullptr);
    return out;
}

// ---- 写文件 ----

Outcome Fail(DWORD error = GetLastError()) {
    Result r = Result::Failed;
    if (error == ERROR_ACCESS_DENIED || error == ERROR_WRITE_PROTECT) r = Result::Denied;
    if (error == ERROR_SHARING_VIOLATION || error == ERROR_USER_MAPPED_FILE) r = Result::Running;
    if (error == ERROR_DISK_FULL || error == ERROR_HANDLE_DISK_FULL) r = Result::Space;
    return {r, error};
}

// 正在运行的程序不允许以写入方式打开
Outcome CanChange(const std::wstring& path) {
    if (!Exists(path)) return {};
    SetFileAttributesW(path.c_str(), FILE_ATTRIBUTE_NORMAL);
    Handle f(CreateFileW(path.c_str(), GENERIC_READ | GENERIC_WRITE | DELETE, FILE_SHARE_READ, nullptr, OPEN_EXISTING, 0, nullptr));
    return f.Ok() ? Outcome() : Fail();
}

Outcome Write(const std::wstring& path, const Bytes& data) {
    std::wstring temp = path + TEMP;
    DWORD error = 0, done = 0;
    {
        Handle f(CreateFileW(temp.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr));
        if (!f.Ok()) return Fail();
        SetLastError(0);
        if (!WriteFile(f.h, data.data(), static_cast<DWORD>(data.size()), &done, nullptr) || done != data.size())
            error = GetLastError() ? GetLastError() : ERROR_WRITE_FAULT;
    }
    if (!error) {
        SetFileAttributesW(path.c_str(), FILE_ATTRIBUTE_NORMAL);
        if (MoveFileExW(temp.c_str(), path.c_str(), MOVEFILE_REPLACE_EXISTING)) return {};
        error = GetLastError();
    }
    DeleteFileW(temp.c_str());
    return Fail(error);
}

Outcome WriteMark(const std::wstring& folder, bool complete) {
    const Package& p = Contents();
    std::string text = "Albion-CN " + p.version + (complete ? "\ncomplete\n" : "\nunfinished\n");
    for (auto& part : p.parts) text += (part.kind == 'k' ? "-" : part.hash) + " " + Narrow(part.target) + "\n";
    return Write(Join(folder, MARK), Bytes(text.begin(), text.end()));
}

bool MakeFolder(const std::wstring& path) {
    if (IsFolder(path)) return true;
    size_t cut = path.find_last_of(L'\\');
    if (cut != std::wstring::npos && cut > 2 && !MakeFolder(path.substr(0, cut))) return false;
    return CreateDirectoryW(path.c_str(), nullptr) || GetLastError() == ERROR_ALREADY_EXISTS;
}

std::wstring Parent(const std::wstring& path) {
    size_t cut = path.find_last_of(L'\\');
    return cut == std::wstring::npos ? L"" : path.substr(0, cut);
}

template <class F>
void Each(const std::wstring& folder, F f) {
    WIN32_FIND_DATAW d;
    HANDLE h = FindFirstFileW(Join(folder, L"*").c_str(), &d);
    if (h == INVALID_HANDLE_VALUE) return;
    do {
        if (wcscmp(d.cFileName, L".") && wcscmp(d.cFileName, L"..")) f(d);
    } while (FindNextFileW(h, &d));
    FindClose(h);
}

bool Empty(const std::wstring& folder) {
    bool any = false;
    Each(folder, [&](const WIN32_FIND_DATAW&) { any = true; });
    return !any;
}

// 游戏自己写的文件，卸载时一并删除。存档不在其中
void RemoveRuntimeFiles(const std::wstring& target) {
    for (auto name : {L"runlog.txt", L"ERROR.LOG"}) DeleteFileW(Join(target, name).c_str());
    std::wstring current = Join(target, L"XLDLIBS\\CURRENT");
    if (GetFileAttributesW(current.c_str()) & FILE_ATTRIBUTE_REPARSE_POINT) return;
    std::vector<std::wstring> names;
    Each(current, [&](const WIN32_FIND_DATAW& d) {
        std::wstring name = d.cFileName;
        if (!(d.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) && name.size() > 4 && !_wcsicmp(name.c_str() + name.size() - 4, L".xld"))
            names.push_back(name);
    });
    for (auto& name : names) DeleteFileW(Join(current, name).c_str());
}

void RemoveEmptyFolders(const std::wstring& target, const std::vector<std::wstring>& files) {
    std::vector<std::wstring> folders = {L"SAVES", L"XLDLIBS\\CURRENT"};
    for (auto& file : files)
        for (std::wstring f = Parent(file); !f.empty(); f = Parent(f)) folders.push_back(f);
    folders.push_back(L"XLDLIBS");
    std::sort(folders.begin(), folders.end(), [](auto& a, auto& b) { return a.size() != b.size() ? a.size() > b.size() : a < b; });
    folders.erase(std::unique(folders.begin(), folders.end()), folders.end());
    for (auto& f : folders) RemoveDirectoryW(Join(target, f).c_str());
    RemoveDirectoryW(target.c_str());
}

// ---- 位置 ----

std::wstring Registry(HKEY root, const wchar_t* key, const wchar_t* name, DWORD view = 0) {
    wchar_t text[MAX_PATH * 4];
    DWORD size = sizeof text;
    if (RegGetValueW(root, key, name, RRF_RT_REG_SZ | view, nullptr, text, &size)) return {};
    std::wstring out = text;
    while (!out.empty() && out.back() == L'\\') out.pop_back();
    return out;
}

std::wstring Known(REFKNOWNFOLDERID id) {
    wchar_t* path = nullptr;
    std::wstring out;
    if (SUCCEEDED(SHGetKnownFolderPath(id, KF_FLAG_DONT_VERIFY, nullptr, &path))) out = path;
    CoTaskMemFree(path);
    return out;
}

// 展开相对路径、短文件名和已存在部分的链接，供比较用
std::wstring Real(const std::wstring& path) {
    wchar_t full[MAX_PATH * 4];
    DWORD n = GetFullPathNameW(path.c_str(), ARRAYSIZE(full), full, nullptr);
    std::wstring rest, at = n && n < ARRAYSIZE(full) ? full : path;
    while (!at.empty()) {
        Handle h(CreateFileW(at.c_str(), 0, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, nullptr, OPEN_EXISTING,
                             FILE_FLAG_BACKUP_SEMANTICS, nullptr));
        if (h.Ok()) {
            n = GetFinalPathNameByHandleW(h.h, full, ARRAYSIZE(full), VOLUME_NAME_DOS);
            if (n && n < ARRAYSIZE(full)) at = !wcsncmp(full, L"\\\\?\\UNC\\", 8) ? L"\\\\" + std::wstring(full + 8) : full + (wcsncmp(full, L"\\\\?\\", 4) ? 0 : 4);
            break;
        }
        size_t cut = at.find_last_of(L'\\');
        if (cut == std::wstring::npos) break;
        rest = at.substr(cut) + rest;
        at.resize(cut);
    }
    while (!at.empty() && at.back() == L'\\') at.pop_back();
    return at + rest;
}

bool Inside(const std::wstring& path, const std::wstring& folder) {
    if (folder.empty()) return false;
    std::wstring a = Real(path) + L"\\", b = Real(folder) + L"\\";
    return a.size() >= b.size() && CompareStringOrdinal(a.c_str(), static_cast<int>(b.size()), b.c_str(), static_cast<int>(b.size()), TRUE) == CSTR_EQUAL;
}

bool Protected(const std::wstring& path) {
    return Inside(path, Known(FOLDERID_ProgramFiles)) || Inside(path, Known(FOLDERID_ProgramFilesX86)) || Inside(path, Known(FOLDERID_Windows));
}

bool Writable(const std::wstring& folder) {
    if (!IsFolder(folder)) return false;
    Handle f(CreateFileW(Join(folder, TEMP).c_str(), GENERIC_WRITE | DELETE, 0, nullptr, CREATE_NEW,
                         FILE_ATTRIBUTE_TEMPORARY | FILE_FLAG_DELETE_ON_CLOSE, nullptr));
    return f.Ok();
}

// 发布安装器之前用脚本生成的测试文件夹，没有安装记录
bool TestFolder(const std::wstring& t) {
    return Exists(Join(t, PROGRAM)) && Exists(Join(t, L"cnfont.dat")) && Exists(Join(t, L"cnwords.dat")) && IsFolder(Join(t, L"ALBIONCD\\XLDLIBS"));
}

std::vector<std::wstring> LinkPaths() {
    std::vector<std::wstring> out;
    for (auto& folder : {Known(FOLDERID_Desktop), Known(FOLDERID_Programs)})
        if (!folder.empty()) out.push_back(Join(folder, LINK));
    return out;
}

std::wstring LinkTarget(const std::wstring& path) {
    IShellLinkW* link = nullptr;
    IPersistFile* file = nullptr;
    wchar_t out[MAX_PATH * 2] = {};
    if (SUCCEEDED(CoCreateInstance(CLSID_ShellLink, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&link)))) {
        if (SUCCEEDED(link->QueryInterface(&file)) && SUCCEEDED(file->Load(path.c_str(), STGM_READ)))
            link->GetPath(out, ARRAYSIZE(out), nullptr, SLGP_RAWPATH);
        if (file) file->Release();
        link->Release();
    }
    return out;
}

bool Ours(const std::wstring& link, const std::wstring& target) {
    return Exists(link) && !_wcsicmp(Real(LinkTarget(link)).c_str(), Real(Join(target, PROGRAM)).c_str());
}

}  // namespace

Bytes Resource(int id) {
    HRSRC found = FindResourceW(nullptr, MAKEINTRESOURCEW(id), RT_RCDATA);
    if (!found) return {};
    auto* data = static_cast<const BYTE*>(LockResource(LoadResource(nullptr, found)));
    return Bytes(data, data + SizeofResource(nullptr, found));
}

bool IsGame(const std::wstring& folder) { return !folder.empty() && Exists(Join(folder, L"game.gog")); }

bool IsInstalled(const std::wstring& folder) { return !folder.empty() && ReadMark(folder).found; }

std::wstring FindGame() {
    wchar_t self[MAX_PATH * 4] = {};
    GetModuleFileNameW(nullptr, self, ARRAYSIZE(self) - 1);
    if (IsGame(Parent(self))) return Parent(self);
    for (DWORD view : {RRF_SUBKEY_WOW6432KEY, RRF_SUBKEY_WOW6464KEY}) {
        std::wstring path = Registry(HKEY_LOCAL_MACHINE, GAME_KEY, L"path", view);
        if (IsGame(path)) return path;
    }
    return {};
}

std::wstring FindTarget(const std::wstring& game) {
    std::wstring last = Registry(HKEY_CURRENT_USER, OWN_KEY, L"Folder");
    if (IsInstalled(last)) return last;
    std::wstring beside = Parent(game);
    if (IsGame(game) && beside.size() > 2 && !Protected(beside) && Writable(beside)) return Join(beside, L"Albion-CN");
    return Join(Known(FOLDERID_LocalAppData), L"Programs\\Albion-CN");
}

State Inspect(const std::wstring& game, const std::wstring& target) {
    if (!IsGame(game)) return State::NoGame;
    if (target.size() < 4 || Inside(target, game) || Inside(game, target) || Protected(target)) return State::BadPlace;
    if (Exists(target)) return State::Occupied;
    if (!IsFolder(target) || Empty(target)) return State::New;
    Mark m = ReadMark(target);
    if (!m.found) return TestFolder(target) ? State::Older : State::Occupied;
    if (m.version != Contents().version) return State::Older;
    if (!m.complete) return State::Broken;
    for (auto& p : Contents().parts) {  // 只比大小，完整校验留给安装过程
        WIN32_FILE_ATTRIBUTE_DATA a;
        if (!GetFileAttributesExW(Join(target, p.target).c_str(), GetFileExInfoStandard, &a) || (p.kind != 'k' && a.nFileSizeLow != p.size))
            return State::Broken;
    }
    return State::Installed;
}

Outcome Install(const std::wstring& game, const std::wstring& target, const Progress& progress) try {
    State state = Inspect(game, target);
    if (state == State::NoGame) return {Result::Unsupported, 0};
    if (state == State::BadPlace || state == State::Occupied) return {Result::BadTarget, 0};
    const Package& package = Contents();
    progress(0);

    // 先在内存里生成并核对全部文件，之后才动目标文件夹
    Bytes data;
    if (!Unpack(data)) return {Result::Failed, ERROR_INVALID_DATA};
    std::vector<Bytes> made(package.parts.size());
    {
        Disc disc(Join(game, L"game.gog"));
        size_t done = 0;
        for (size_t i = 0; i < made.size(); i++) {
            const Part& p = package.parts[i];
            if (p.offset + p.length > data.size()) return {Result::Failed, ERROR_INVALID_DATA};
            Bytes own(data.begin() + p.offset, data.begin() + p.offset + p.length), source;
            if (!p.source.empty() && !disc.Get(p.source, source)) return {Result::Unsupported, 0};
            bool ok = true;
            if (p.kind == 'c') made[i].swap(source);
            else if (p.kind == 'd') ok = Patch(source, own, made[i]);
            else if (p.kind == 'v') ok = RebuildVideo(source, own, made[i]);
            else made[i].swap(own);
            if (!ok || made[i].size() != p.size || Digest(made[i]) != p.hash)
                return p.source.empty() ? Outcome{Result::Failed, ERROR_INVALID_DATA} : Outcome{Result::Unsupported, 0};
            done += p.size;
            progress(static_cast<int>(60 * done / package.total));
        }
    }

    bool fresh = state == State::New, existed = IsFolder(target);
    Mark old = ReadMark(target);
    Outcome o = CanChange(Join(target, PROGRAM));
    if (o.result != Result::Ok) return o;
    std::wstring at = target;
    while (!IsFolder(at) && !Parent(at).empty()) at = Parent(at);
    ULARGE_INTEGER space;
    if (GetDiskFreeSpaceExW((at + L"\\").c_str(), &space, nullptr, nullptr) && space.QuadPart < (fresh ? package.total + (32u << 20) : 64u << 20))
        return {Result::Space, ERROR_DISK_FULL};
    std::vector<std::wstring> written;
    if (!MakeFolder(target)) return Fail();
    for (auto folder : {L"SAVES", L"XLDLIBS\\CURRENT"})
        if (!MakeFolder(Join(target, folder))) o = Fail();
    if (o.result == Result::Ok) o = WriteMark(target, false);
    size_t done = 0;
    for (size_t i = 0; i < made.size() && o.result == Result::Ok; i++) {
        const Part& p = package.parts[i];
        std::wstring path = Join(target, p.target);
        Bytes there;
        bool skip = Exists(path) && (p.kind == 'k' || (Read(path, there) && there == made[i]));
        if (!skip) {
            if (!MakeFolder(Parent(path))) o = Fail();
            else o = Write(path, made[i]);
            if (o.result == Result::Ok && (!Read(path, there) || there != made[i])) o = Fail(ERROR_CRC);
            written.push_back(p.target);
        }
        made[i] = Bytes();
        done += p.size;
        progress(static_cast<int>(60 + 39 * done / package.total));
    }
    if (o.result == Result::Ok) {
        // 旧版本有、新版本没有的文件，没被改过才删
        for (auto& f : old.files) {
            bool still = false;
            for (auto& p : package.parts) still = still || !_wcsicmp(p.target.c_str(), f.second.c_str());
            Bytes there;
            if (!still && f.first != "-" && Read(Join(target, f.second), there) && Digest(there) == f.first)
                DeleteFileW(Join(target, f.second).c_str());
        }
        o = WriteMark(target, true);
    }
    if (o.result != Result::Ok && fresh) {  // 新装没有成功就收拾干净
        for (auto& name : written) DeleteFileW(Join(target, name).c_str());
        DeleteFileW(Join(target, MARK).c_str());
        RemoveEmptyFolders(target, written);
        if (existed) CreateDirectoryW(target.c_str(), nullptr);
    }
    progress(100);
    return o;
} catch (const std::bad_alloc&) {
    return {Result::Failed, ERROR_NOT_ENOUGH_MEMORY};
}

Outcome Uninstall(const std::wstring& target) {
    Mark m = ReadMark(target);
    if (!m.found) return {Result::BadTarget, 0};
    Outcome o = CanChange(Join(target, PROGRAM));
    if (o.result != Result::Ok) return o;
    std::vector<std::wstring> names;
    for (auto& f : m.files) {
        std::wstring path = Join(target, f.second);
        names.push_back(f.second);
        if (!Exists(path) || !Inside(path, target)) continue;
        Bytes there;
        if (f.first != "-" && (!Read(path, there) || Digest(there) != f.first)) {
            o.kept++;
            continue;
        }
        SetFileAttributesW(path.c_str(), FILE_ATTRIBUTE_NORMAL);
        if (!DeleteFileW(path.c_str())) return Fail();
    }
    RemoveRuntimeFiles(target);
    if (!DeleteFileW(Join(target, MARK).c_str())) return Fail();
    RemoveEmptyFolders(target, names);
    o.saves = IsFolder(Join(target, L"SAVES"));
    return o;
}

void Remember(const std::wstring& target) {
    if (target.empty()) RegDeleteTreeW(HKEY_CURRENT_USER, OWN_KEY);
    else RegSetKeyValueW(HKEY_CURRENT_USER, OWN_KEY, L"Folder", REG_SZ, target.c_str(), static_cast<DWORD>((target.size() + 1) * sizeof(wchar_t)));
}

bool HasShortcuts(const std::wstring& target) {
    for (auto& path : LinkPaths())
        if (Ours(path, target)) return true;
    return false;
}

void SetShortcuts(const std::wstring& target, bool on) {
    for (auto& path : LinkPaths()) {
        if (Exists(path) && !Ours(path, target) && Exists(LinkTarget(path))) continue;  // 指向别处的同名快捷方式不动
        if (!on) {
            if (Exists(path)) DeleteFileW(path.c_str());
            continue;
        }
        IShellLinkW* link = nullptr;
        IPersistFile* file = nullptr;
        if (FAILED(CoCreateInstance(CLSID_ShellLink, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&link)))) return;
        link->SetPath(Join(target, PROGRAM).c_str());
        link->SetWorkingDirectory(target.c_str());
        link->SetIconLocation(Join(target, L"albion-cn.ico").c_str(), 0);
        link->SetDescription(L"《阿尔比恩》简体中文版");
        if (SUCCEEDED(link->QueryInterface(&file))) {
            file->Save(path.c_str(), TRUE);
            file->Release();
        }
        link->Release();
    }
}

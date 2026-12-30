// 安装器窗口。照游戏的样子画：石面板、金边框、藤蔓标题。
#include "core.h"
#include "icons.h"
#include "resource.h"
#include "version.h"
#include <windowsx.h>
#include <objidl.h>
#include <shellapi.h>
#include <shlobj.h>
#include <shlwapi.h>
#include <gdiplus.h>
#include <algorithm>
#include <memory>
#include <thread>

using namespace Gdiplus;

namespace {

const float WIDTH = 960, HEIGHT = 640;
const RectF PANEL(110, 300, 740, 268);
const float BUTTON_TOP = 506, BUTTON_HEIGHT = 42;
const wchar_t TITLE[] = L"阿尔比恩 简体中文汉化版";
const wchar_t SITE[] = L"https://github.com/jyh9521/Albion-CN";
const UINT WM_STEP = WM_APP + 1, WM_DONE = WM_APP + 2;

struct Link {
    const wchar_t *name, *address;
    const Curve* icon;
    int count;
};
const Link LINKS[] = {{L"作者博客", L"https://blog.blfy.cc/", ICON_BLOG, ARRAYSIZE(ICON_BLOG)},
                      {L"哔哩哔哩", L"https://space.bilibili.com/10119", ICON_BILIBILI, ARRAYSIZE(ICON_BILIBILI)}};

enum Look { Stone, Oval, Check, Minimise, Close, Web };
struct Control {
    RectF box;
    std::wstring text;
    std::function<void()> action;
    bool enabled = true;
    Look look = Stone;
    int link = 0;
};

HWND window;
float scale = 1;
std::wstring game, target;
State state = State::NoGame;
std::wstring heading, body;
std::vector<Control> controls;  // 前面是页面里的，最后四个固定：最小化、关闭、两个网址
int hot = -1, focus = -1;
bool keyboard = false, busy = false, shortcuts = true;
int percent = -1;
std::unique_ptr<Bitmap> scene, backdrop, oval, oval_lit;
std::unique_ptr<PrivateFontCollection> fonts;
std::unique_ptr<FontFamily> book, plain;
Bytes font_data;

void ShowHome();

std::unique_ptr<Bitmap> Load(const Bytes& data) {
    IStream* stream = SHCreateMemStream(data.data(), static_cast<UINT>(data.size()));
    std::unique_ptr<Bitmap> out(Bitmap::FromStream(stream));
    if (stream) stream->Release();
    return out;
}

// ---- 绘制 ----

const Color GOLD(255, 236, 186, 84), PALE(255, 233, 228, 214), DIM(255, 132, 126, 118), SHADOW(220, 0, 0, 0);

void Setup(Graphics& g) {
    g.SetSmoothingMode(SmoothingModeAntiAlias);
    g.SetInterpolationMode(InterpolationModeHighQualityBicubic);
    g.SetPixelOffsetMode(PixelOffsetModeHighQuality);
    g.SetTextRenderingHint(TextRenderingHintAntiAlias);
    g.ScaleTransform(scale, scale);
}

void BuildScene() {
    int w = static_cast<int>(WIDTH * scale + .5f), h = static_cast<int>(HEIGHT * scale + .5f);
    scene.reset(new Bitmap(w, h, PixelFormat32bppPARGB));
    Graphics g(scene.get());
    Setup(g);
    ImageAttributes edge;
    edge.SetWrapMode(WrapModeTileFlipXY);
    if (backdrop)
        g.DrawImage(backdrop.get(), RectF(0, 0, WIDTH, HEIGHT), 0, 0, static_cast<REAL>(backdrop->GetWidth()),
                    static_cast<REAL>(backdrop->GetHeight()), UnitPixel, &edge);
}

// 和游戏里一样，字的右下方有一道黑影
void Text(Graphics& g, const std::wstring& text, float size, const RectF& box, Color color, StringAlignment align = StringAlignmentCenter,
          const FontFamily* family = nullptr, bool path = false) {
    Font font(family ? family : book.get(), size, FontStyleRegular, UnitPixel);
    StringFormat format;
    format.SetAlignment(align);
    if (path) {
        format.SetFormatFlags(StringFormatFlagsNoWrap);
        format.SetTrimming(StringTrimmingEllipsisPath);
        format.SetLineAlignment(StringAlignmentCenter);
    }
    SolidBrush dark(SHADOW), brush(color);
    RectF under = box;
    under.Offset(size * .07f, size * .09f);
    g.DrawString(text.c_str(), -1, &font, under, &format, &dark);
    g.DrawString(text.c_str(), -1, &font, box, &format, &brush);
}

// 石面上刻出的凹槽或凸起的按钮
void Slab(Graphics& g, const RectF& r, bool raised, bool lit) {
    SolidBrush face(raised ? (lit ? Color(120, 112, 88, 44) : Color(70, 120, 116, 108)) : Color(120, 0, 0, 0));
    g.FillRectangle(&face, r);
    Pen light(raised ? Color(150, 190, 184, 172) : Color(70, 190, 184, 172), 1.4f), dark(Color(210, 0, 0, 0), 1.4f);
    Pen *top = raised ? &light : &dark, *bottom = raised ? &dark : &light;
    g.DrawLine(top, r.X, r.Y, r.GetRight(), r.Y);
    g.DrawLine(top, r.X, r.Y, r.X, r.GetBottom());
    g.DrawLine(bottom, r.X, r.GetBottom(), r.GetRight(), r.GetBottom());
    g.DrawLine(bottom, r.GetRight(), r.Y, r.GetRight(), r.GetBottom());
}

void DrawIcon(Graphics& g, const Link& link, const RectF& c, Color color) {
    const float size = 22, unit = size / ICON_BOX, x = c.X + 9, y = c.Y + (c.Height - size) / 2;
    GraphicsPath icon(FillModeWinding);
    for (int k = 0; k < link.count; k++) {
        const Curve& v = link.icon[k];
        if (v.first) icon.StartFigure();
        icon.AddBezier(x + v.p[0] * unit, y + v.p[1] * unit, x + v.p[2] * unit, y + v.p[3] * unit, x + v.p[4] * unit,
                       y + v.p[5] * unit, x + v.p[6] * unit, y + v.p[7] * unit);
        if (v.last) icon.CloseFigure();
    }
    SolidBrush brush(color);
    g.FillPath(&brush, &icon);
}

void DrawControl(Graphics& g, const Control& c, bool lit) {
    Color color = !c.enabled ? DIM : lit ? GOLD : PALE;
    const RectF& b = c.box;
    switch (c.look) {
    case Stone: {
        Slab(g, b, true, lit && c.enabled);
        const float size = 17;
        Text(g, c.text, size, RectF(b.X, b.Y + (b.Height - size * 1.3f) / 2, b.Width, size * 1.6f), color);
        break;
    }
    case Oval: {
        RectF r(b.X - 11, b.Y - 8, b.Width + 22, b.Height + 16);
        Bitmap* image = lit && c.enabled ? oval_lit.get() : oval.get();
        ColorMatrix grey = {{{.2f, .2f, .2f, 0, 0}, {.3f, .3f, .3f, 0, 0}, {.1f, .1f, .1f, 0, 0}, {0, 0, 0, .8f, 0}, {0, 0, 0, 0, 1}}};
        ImageAttributes look;
        look.SetWrapMode(WrapModeTileFlipXY);
        if (!c.enabled) look.SetColorMatrix(&grey);
        if (image) g.DrawImage(image, r, 0, 0, static_cast<REAL>(image->GetWidth()), static_cast<REAL>(image->GetHeight()), UnitPixel, &look);
        Text(g, c.text, 20, RectF(b.X, b.Y + 8, b.Width, 34), c.enabled ? lit ? Color(255, 255, 240, 176) : Color(255, 244, 240, 230) : DIM);
        break;
    }
    case Check: {
        RectF tick(b.X, b.Y + 5, 18, 18);
        Slab(g, tick, false, false);
        if (shortcuts) {
            Pen pen(GOLD, 3);
            pen.SetStartCap(LineCapRound), pen.SetEndCap(LineCapRound), pen.SetLineJoin(LineJoinRound);
            PointF p[] = {{tick.X + 4, tick.Y + 9}, {tick.X + 8, tick.Y + 14}, {tick.X + 15, tick.Y + 4}};
            g.DrawLines(&pen, p, 3);
        }
        Text(g, c.text, 16, RectF(b.X + 24, b.Y + 4, b.Width - 24, 26), color, StringAlignmentNear);
        break;
    }
    case Web:
        Slab(g, b, true, lit);
        DrawIcon(g, LINKS[c.link], b, color);
        Text(g, c.text, 16, RectF(b.X + 34, b.Y + (b.Height - 21) / 2, b.Width - 36, 26), color, StringAlignmentNear);
        break;
    default: {
        Pen dark(SHADOW, 6), line(color, 2.4f);
        for (Pen* p : {&dark, &line}) {
            p->SetStartCap(LineCapRound), p->SetEndCap(LineCapRound);
            if (c.look == Minimise) g.DrawLine(p, b.X + 9, b.Y + 21, b.X + 23, b.Y + 21);
            else g.DrawLine(p, b.X + 9, b.Y + 9, b.X + 23, b.Y + 23), g.DrawLine(p, b.X + 23, b.Y + 9, b.X + 9, b.Y + 23);
        }
    }
    }
}

std::wstring StateText(Color& color) {
    const Color good(255, 150, 214, 92), warn(255, 255, 178, 84);
    color = warn;
    switch (state) {
    case State::NoGame: return L"没有找到 GOG 版游戏，请选择它的目录";
    case State::New: color = PALE; return L"可以安装，需要约 160 MB 空间";
    case State::Installed: color = good; return L"汉化已安装";
    case State::Older: return L"这里是其他版本的汉化，可以更新，存档会保留";
    case State::Broken: return L"上次没有装完，或者有文件缺失，请点“修复”";
    case State::Occupied: return L"这个文件夹里有其他东西，请换一个位置";
    case State::BadPlace: return L"不能装在这里，请换一个位置（不能是游戏原目录或 Program Files）";
    }
    return {};
}

void Draw(HDC dc) {
    if (!scene) BuildScene();
    Bitmap frame(scene->GetWidth(), scene->GetHeight(), PixelFormat32bppPARGB);
    {
        Graphics g(&frame);
        g.DrawImage(scene.get(), 0, 0, scene->GetWidth(), scene->GetHeight());
        Setup(g);
        const float left = PANEL.X + 34, right = PANEL.GetRight() - 34;
        if (heading.empty()) {
            const std::pair<const wchar_t*, std::wstring> rows[] = {{L"GOG 目录", game.empty() ? L"未选择" : game}, {L"汉化版装到", target}};
            for (int i = 0; i < 2; i++) {
                float y = PANEL.Y + 26 + 46.f * i;
                Text(g, rows[i].first, 17, RectF(left, y + 5, 100, 26), GOLD, StringAlignmentNear);
                RectF slot(left + 102, y, right - left - 102 - 84, 32);
                Slab(g, slot, false, false);
                Text(g, rows[i].second, 14, RectF(slot.X + 8, slot.Y, slot.Width - 16, slot.Height), PALE, StringAlignmentNear, plain.get(), true);
            }
            Color color;
            std::wstring text = StateText(color);
            Text(g, text, 18, RectF(left, PANEL.Y + 126, right - left, 30), color);
        } else {
            Text(g, heading, 28, RectF(left, PANEL.Y + 24, right - left, 44), GOLD);
            Text(g, body, 17, RectF(left, PANEL.Y + 74, right - left, 128), PALE);
            if (percent >= 0) {
                RectF bar(left + 60, PANEL.Y + 140, right - left - 120, 22);
                Slab(g, bar, false, false);
                float w = (bar.Width - 6) * percent / 100;
                if (w > 1) {
                    LinearGradientBrush fill(RectF(bar.X, bar.Y + 2, bar.Width, bar.Height - 3), Color(255, 172, 210, 74), Color(255, 52, 84, 26), LinearGradientModeVertical);
                    g.FillRectangle(&fill, RectF(bar.X + 3, bar.Y + 3, w, bar.Height - 6));
                }
            }
        }
        for (int i = 0; i < static_cast<int>(controls.size()); i++)
            DrawControl(g, controls[i], controls[i].enabled && (i == hot || (keyboard && i == focus)));
        Text(g, L"版本 " VERSION L"　非官方爱好者汉化，不含游戏数据", 14, RectF(PANEL.X, HEIGHT - 45, 420, 24), Color(255, 190, 184, 172), StringAlignmentNear);
    }
    Graphics(dc).DrawImage(&frame, 0, 0, frame.GetWidth(), frame.GetHeight());
}

void Repaint(bool now = false) {
    InvalidateRect(window, nullptr, FALSE);
    if (now) UpdateWindow(window);
}

// ---- 页面 ----

void Quit() { DestroyWindow(window); }
void Open(const wchar_t* what) { ShellExecuteW(window, L"open", what, nullptr, nullptr, SW_SHOWNORMAL); }

struct Choice {
    std::wstring text;
    std::function<void()> action;
    bool enabled = true;
};

void Page(const std::wstring& title, const std::wstring& text, const std::vector<Choice>& row, std::vector<Control> extra = {}) {
    heading = title;
    body = text;
    percent = -1;
    controls.clear();
    const float gap = 24, wide = 150, all = row.size() * (wide + gap) - gap;
    for (size_t i = 0; i < row.size(); i++)
        controls.push_back({RectF((WIDTH - all) / 2 + i * (wide + gap), BUTTON_TOP, wide, BUTTON_HEIGHT), row[i].text, row[i].action, row[i].enabled, Oval});
    controls.insert(controls.end(), extra.begin(), extra.end());
    for (int i = 0; i < 2; i++) {
        const wchar_t* address = LINKS[i].address;
        controls.push_back({RectF(PANEL.GetRight() - 236 + 122.f * i, HEIGHT - 52, 114, 34), LINKS[i].name, [address] { Open(address); }, true, Web, i});
    }
    controls.push_back({RectF(WIDTH - 88, 12, 32, 32), L"最小化", [] { ShowWindow(window, SW_MINIMIZE); }, true, Minimise});
    controls.push_back({RectF(WIDTH - 50, 12, 32, 32), L"关闭", Quit, true, Close});
    hot = focus = -1;
    for (int i = static_cast<int>(controls.size()) - 1; i >= 0; i--)
        if (controls[i].enabled) focus = i;
    SetWindowTextW(window, title.empty() ? TITLE : (std::wstring(TITLE) + L"：" + title).c_str());
    Repaint();
}

void Play() {
    std::wstring program = target + L"\\SR-Main.exe";
    if (reinterpret_cast<INT_PTR>(ShellExecuteW(window, L"open", program.c_str(), nullptr, target.c_str(), SW_SHOWNORMAL)) > 32) Quit();
    else Page(L"没能启动游戏", L"请检查杀毒软件是否拦截了 SR-Main.exe，\n或者返回后点“修复”重新安装。", {{L"返回", ShowHome}});
}

std::wstring Explain(const Outcome& o) {
    switch (o.result) {
    case Result::Ok: return {};
    case Result::Running: return L"游戏正在运行，或者文件被其他程序占用。\n请关闭游戏后再试。";
    case Result::Denied: return L"系统不允许写入这个文件夹。\n请返回后换一个位置，或检查杀毒软件是否拦截。";
    case Result::Unsupported: return L"这里的 game.gog 和支持的版本不同，没有做任何改动。\n目前只支持 GOG 的英文版 1.38，请在 GOG Galaxy 里把语言设为英语，\n再用“验证／修复”恢复原版文件后重试。";
    case Result::BadTarget: return L"这个文件夹不能用，请返回后换一个位置。";
    case Result::Space: return L"磁盘空间不够，需要约 160 MB。\n请腾出空间，或返回后换一个位置。";
    case Result::Failed: break;
    }
    return L"没有完成。错误代码 " + std::to_wstring(o.error) + L"\n请重新下载安装器，或检查磁盘后再试。";
}

void Finish(bool install, const Outcome& o) {
    if (o.result != Result::Ok) {
        Page(install ? L"安装没有完成" : L"卸载没有完成", Explain(o), {{L"返回", ShowHome}});
        return;
    }
    if (install) {
        Remember(target);
        SetShortcuts(target, shortcuts);
        Page(L"安装完成", shortcuts ? L"桌面和开始菜单里有“阿尔比恩”的快捷方式，不用再从 GOG 启动。\n存档在汉化版文件夹的 SAVES 里，和原版互不影响。"
                                    : L"请运行汉化版文件夹里的 SR-Main.exe，不用再从 GOG 启动。\n存档在同一个文件夹的 SAVES 里，和原版互不影响。",
             {{L"开始游戏", Play}, {L"打开文件夹", [] { Open(target.c_str()); }}, {L"返回", ShowHome}});
        return;
    }
    SetShortcuts(target, false);
    Remember(L"");
    std::wstring text = L"汉化版已删除，GOG 原版没有改动。";
    if (o.saves) text += L"\n你的存档还留在原文件夹的 SAVES 里，不需要的话可以自己删掉。";
    if (o.kept) text += L"\n有 " + std::to_wstring(o.kept) + L" 个文件被改动过，没有删除。";
    std::vector<Choice> row = {{L"返回", ShowHome}, {L"退出", Quit}};
    if (o.saves || o.kept) row.insert(row.begin(), {L"打开文件夹", [] { Open(target.c_str()); }});
    Page(L"卸载完成", text, row);
}

void Run(bool install) {
    Page(install ? L"正在安装" : L"正在卸载", L"请稍候", {});
    if (install) percent = 0;
    busy = true;
    for (auto& c : controls) c.enabled = c.look == Minimise;
    Repaint(true);
    std::thread([install, from = game, to = target] {
        Outcome o = install ? Install(from, to, [](int p) { PostMessageW(window, WM_STEP, p, 0); }) : Uninstall(to);
        PostMessageW(window, WM_DONE, install, reinterpret_cast<LPARAM>(new Outcome(o)));
    }).detach();
}

void AskUninstall() {
    Page(L"卸载汉化版？", L"会删除下面这个文件夹里的汉化版，存档会保留。\n" + target, {{L"返回", ShowHome}, {L"卸载", [] { Run(false); }}});
}

std::wstring Pick(const wchar_t* title, const std::wstring& start) {
    IFileOpenDialog* dialog = nullptr;
    std::wstring out;
    if (FAILED(CoCreateInstance(CLSID_FileOpenDialog, nullptr, CLSCTX_ALL, IID_PPV_ARGS(&dialog)))) return out;
    DWORD options = 0;
    dialog->GetOptions(&options);
    dialog->SetOptions(options | FOS_PICKFOLDERS | FOS_FORCEFILESYSTEM);
    dialog->SetTitle(title);
    IShellItem *item = nullptr, *folder = nullptr;
    if (!start.empty() && SUCCEEDED(SHCreateItemFromParsingName(start.c_str(), nullptr, IID_PPV_ARGS(&folder)))) dialog->SetFolder(folder), folder->Release();
    wchar_t* path = nullptr;
    if (SUCCEEDED(dialog->Show(window)) && SUCCEEDED(dialog->GetResult(&item)) && SUCCEEDED(item->GetDisplayName(SIGDN_FILESYSPATH, &path))) out = path;
    CoTaskMemFree(path);
    if (item) item->Release();
    dialog->Release();
    while (!out.empty() && out.back() == L'\\') out.pop_back();
    return out;
}

void ChooseGame() {
    std::wstring picked = Pick(L"选择 GOG 版《Albion》的目录（里面有 game.gog）", game);
    if (picked.empty()) return;
    if (IsGame(picked)) {
        bool suggested = !IsInstalled(target);
        game = picked;
        if (suggested) target = FindTarget(game);
        ShowHome();
    } else {
        Page(L"不是游戏目录", L"选中的文件夹里没有 game.gog。\n在 GOG Galaxy 里打开游戏的设置菜单，选“管理安装”，再选“显示文件夹”，\n就能看到游戏目录。",
             {{L"重新选择", ChooseGame}, {L"返回", ShowHome}});
    }
}

void ChooseTarget() {
    std::wstring picked = Pick(L"选择汉化版的安装位置", L"");
    if (picked.empty()) return;
    State s = Inspect(game, picked);
    if (s == State::Occupied || picked.size() < 4) picked += L"\\Albion-CN";  // 选了已有内容的文件夹，就在里面新建一个
    target = picked;
    ShowHome();
}

void ShowHome() {
    state = Inspect(game, target);
    if (state == State::Installed) shortcuts = HasShortcuts(target);
    bool ready = state == State::New || state == State::Older || state == State::Broken;
    float right = PANEL.GetRight() - 34;
    std::vector<Control> extra = {{RectF(right - 72, PANEL.Y + 26, 72, 32), L"更改", ChooseGame},
                                  {RectF(right - 72, PANEL.Y + 72, 72, 32), L"更改", ChooseTarget},
                                  {RectF(WIDTH / 2 - 124, PANEL.Y + 164, 248, 30), L"在桌面和开始菜单放快捷方式", [] {
                                       shortcuts = !shortcuts;
                                       if (state == State::Installed) SetShortcuts(target, shortcuts);
                                       Repaint();
                                   }, ready || state == State::Installed, Check}};
    std::vector<Choice> row;
    if (state == State::Installed) row = {{L"开始游戏", Play}, {L"打开文件夹", [] { Open(target.c_str()); }}};
    else row = {{state == State::Older ? L"更新汉化" : state == State::Broken ? L"修复" : L"安装汉化", [] { Run(true); }, ready}};
    if (IsInstalled(target)) row.push_back({L"卸载", AskUninstall});
    row.push_back({L"退出", Quit});
    Page(L"", L"", row, extra);
    if (state == State::NoGame) focus = static_cast<int>(row.size());
}

// ---- 窗口 ----

float FitScale(UINT dpi, HMONITOR monitor) {
    MONITORINFO info = {sizeof info};
    GetMonitorInfoW(monitor, &info);
    float w = static_cast<float>(info.rcWork.right - info.rcWork.left), h = static_cast<float>(info.rcWork.bottom - info.rcWork.top);
    return (std::min)({dpi / 96.f, w * .96f / WIDTH, h * .96f / HEIGHT});
}

void Place(HMONITOR monitor) {
    MONITORINFO info = {sizeof info};
    GetMonitorInfoW(monitor, &info);
    int w = static_cast<int>(WIDTH * scale + .5f), h = static_cast<int>(HEIGHT * scale + .5f);
    scene.reset();
    SetWindowPos(window, nullptr, (info.rcWork.left + info.rcWork.right - w) / 2, (info.rcWork.top + info.rcWork.bottom - h) / 2,
                 w, h, SWP_NOZORDER | SWP_NOACTIVATE);
}

int Hit(PointF p) {
    for (int i = 0; i < static_cast<int>(controls.size()); i++)
        if (controls[i].box.Contains(p)) return i;
    return -1;
}

void Press(int i) {
    if (i < 0 || i >= static_cast<int>(controls.size()) || !controls[i].enabled) return;
    auto action = controls[i].action;  // 动作会换掉整个列表
    if (action) action();
}

void MoveFocus(int step) {
    int n = static_cast<int>(controls.size());
    for (int i = 1; i <= n; i++) {
        int at = ((focus + step * i) % n + n) % n;
        if (controls[at].enabled) {
            focus = at;
            break;
        }
    }
    keyboard = true;
    Repaint();
}

LRESULT CALLBACK Procedure(HWND w, UINT message, WPARAM wp, LPARAM lp) {
    PointF at(GET_X_LPARAM(lp) / scale, GET_Y_LPARAM(lp) / scale);
    switch (message) {
    case WM_ERASEBKGND: return 1;
    case WM_PAINT: {
        PAINTSTRUCT ps;
        Draw(BeginPaint(w, &ps));
        EndPaint(w, &ps);
        return 0;
    }
    case WM_PRINTCLIENT: Draw(reinterpret_cast<HDC>(wp)); return 0;
    case WM_NCHITTEST: {
        POINT p = {GET_X_LPARAM(lp), GET_Y_LPARAM(lp)};
        ScreenToClient(w, &p);
        return Hit(PointF(p.x / scale, p.y / scale)) >= 0 ? HTCLIENT : HTCAPTION;
    }
    case WM_NCMOUSEMOVE:
    case WM_MOUSELEAVE:
        if (hot >= 0) hot = -1, Repaint();
        break;
    case WM_NCLBUTTONDBLCLK: return 0;
    case WM_MOUSEMOVE: {
        int hit = Hit(at);
        if (hit != hot || keyboard) hot = hit, keyboard = false, Repaint();
        TRACKMOUSEEVENT leave = {sizeof leave, TME_LEAVE, w, 0};
        TrackMouseEvent(&leave);
        return 0;
    }
    case WM_SETCURSOR: {
        POINT p;
        GetCursorPos(&p);
        ScreenToClient(w, &p);
        int hit = Hit(PointF(p.x / scale, p.y / scale));
        SetCursor(LoadCursorW(nullptr, hit >= 0 && controls[hit].enabled ? IDC_HAND : IDC_ARROW));
        return TRUE;
    }
    case WM_LBUTTONUP: Press(Hit(at)); return 0;
    case WM_KEYDOWN:
        if (busy) return 0;
        if (wp == VK_RIGHT || wp == VK_DOWN || (wp == VK_TAB && GetKeyState(VK_SHIFT) >= 0)) MoveFocus(1);
        else if (wp == VK_LEFT || wp == VK_UP || wp == VK_TAB) MoveFocus(-1);
        else if (wp == VK_RETURN || wp == VK_SPACE) Press(focus);
        else if (wp == VK_ESCAPE) {
            if (heading.empty()) Quit();
            else ShowHome();
        } else if (wp == VK_F1) Open(SITE);
        return 0;
    case WM_STEP:
        if (busy && percent != static_cast<int>(wp)) percent = static_cast<int>(wp), Repaint();
        return 0;
    case WM_DONE: {
        std::unique_ptr<Outcome> o(reinterpret_cast<Outcome*>(lp));
        busy = false;
        Finish(wp != 0, *o);
        return 0;
    }
    case WM_DPICHANGED: {
        HMONITOR monitor = MonitorFromWindow(w, MONITOR_DEFAULTTONEAREST);
        scale = FitScale(HIWORD(wp), monitor);
        Place(monitor);
        Repaint();
        return 0;
    }
    case WM_CLOSE:
        if (!busy) Quit();
        return 0;
    case WM_DESTROY: PostQuitMessage(0); return 0;
    }
    return DefWindowProcW(w, message, wp, lp);
}

}  // namespace

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE, PWSTR, int show) {
    int count = 0, quiet = 0;  // 不显示窗口：1 安装，2 卸载，3 只返回状态
    wchar_t** args = CommandLineToArgvW(GetCommandLineW(), &count);
    for (int i = 1; i < count; i++) {
        std::wstring a = args[i];
        if (a == L"--game" && i + 1 < count) game = args[++i];
        else if (a == L"--target" && i + 1 < count) target = args[++i];
        else if (a == L"--install") quiet = 1;
        else if (a == L"--uninstall") quiet = 2;
        else if (a == L"--state") quiet = 3;
    }
    LocalFree(args);
    if (game.empty()) game = FindGame();
    if (target.empty()) target = FindTarget(game);
    if (quiet == 1) return static_cast<int>(Install(game, target, [](int) {}).result);
    if (quiet == 2) return static_cast<int>(Uninstall(target).result);
    if (quiet == 3) return static_cast<int>(Inspect(game, target));

    if (FAILED(CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED | COINIT_DISABLE_OLE1DDE))) return 1;
    ULONG_PTR token;
    GdiplusStartupInput input;
    GdiplusStartup(&token, &input, nullptr);
    {
        backdrop = Load(Resource(IDR_BACKDROP));
        oval = Load(Resource(IDR_BUTTON)), oval_lit = Load(Resource(IDR_BUTTON_LIT));
        font_data = Resource(IDR_FONT);
        fonts.reset(new PrivateFontCollection);
        fonts->AddMemoryFont(font_data.data(), static_cast<INT>(font_data.size()));
        book.reset(new FontFamily);
        int found = 0;
        fonts->GetFamilies(1, book.get(), &found);
        plain.reset(new FontFamily(L"Microsoft YaHei UI"));
        if (!plain->IsAvailable()) plain.reset(FontFamily::GenericSansSerif()->Clone());
        if (!found) book.reset(plain->Clone());

        WNDCLASSEXW wc = {sizeof wc};
        wc.lpfnWndProc = Procedure;
        wc.hInstance = instance;
        wc.lpszClassName = L"AlbionCNSetup";
        wc.hIcon = LoadIconW(instance, MAKEINTRESOURCEW(IDI_MAIN));
        wc.hIconSm = static_cast<HICON>(LoadImageW(instance, MAKEINTRESOURCEW(IDI_MAIN), IMAGE_ICON, GetSystemMetrics(SM_CXSMICON),
                                                   GetSystemMetrics(SM_CYSMICON), 0));
        RegisterClassExW(&wc);
        POINT cursor = {};
        GetCursorPos(&cursor);
        HMONITOR monitor = MonitorFromPoint(cursor, MONITOR_DEFAULTTOPRIMARY);
        MONITORINFO info = {sizeof info};
        GetMonitorInfoW(monitor, &info);
        window = CreateWindowExW(WS_EX_APPWINDOW, wc.lpszClassName, TITLE, WS_POPUP | WS_SYSMENU | WS_MINIMIZEBOX,
                                 info.rcWork.left, info.rcWork.top, 100, 100, nullptr, nullptr, instance, nullptr);
        if (window) {
            scale = FitScale(GetDpiForWindow(window), monitor);
            Place(monitor);
            ShowHome();
            ShowWindow(window, show);
            SetForegroundWindow(window);
            MSG m;
            while (GetMessageW(&m, nullptr, 0, 0) > 0) {
                TranslateMessage(&m);
                DispatchMessageW(&m);
            }
        }
        scene.reset(), backdrop.reset(), oval.reset(), oval_lit.reset(), book.reset(), plain.reset(), fonts.reset();
    }
    GdiplusShutdown(token);
    CoUninitialize();
    return 0;
}

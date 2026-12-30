#include "smacker.h"
#include <algorithm>
#include <cstring>
#include <exception>

namespace {

const size_t HEADER = 104;
enum Kind { MONO, FULL, SKIP, SOLID };
enum Tree { MMAP, MCLR, PIXEL, TYPE };
struct Bad {};  // 数据不完整

int Run(int index) { return index < 59 ? index + 1 : 128 << (index - 59); }

DWORD U32(const Bytes& b, size_t at) {
    if (at + 4 > b.size()) throw Bad();
    DWORD v;
    memcpy(&v, &b[at], 4);
    return v;
}

struct Reader {
    const BYTE* data;
    size_t bits, at = 0;
    Reader(const BYTE* d, size_t size) : data(d), bits(size * 8) {}
    int Bit() {
        if (at >= bits) throw Bad();
        int v = data[at >> 3] >> (at & 7) & 1;
        at++;
        return v;
    }
    int Get(int n) {
        int v = 0;
        for (int i = 0; i < n; i++) v |= Bit() << i;
        return v;
    }
};

// 节点：child[0]、child[1] 是下标；叶子的 child[0] 为 -1，值在 child[1]
struct Coding {
    struct Node { int child[2]; };
    std::vector<Node> nodes;
    std::vector<unsigned long long> codes;
    std::vector<BYTE> lengths;
    int recent[3] = {-1, -1, -1};  // 三个特殊叶子

    static int Small(Reader& r, std::vector<Node>& out, int depth = 0) {
        if (depth > 64) throw Bad();
        int me = static_cast<int>(out.size());
        out.push_back({{-1, 0}});
        if (r.Bit()) {
            int a = Small(r, out, depth + 1), b = Small(r, out, depth + 1);
            out[me] = {{a, b}};
        } else out[me].child[1] = r.Get(8);
        return me;
    }
    static int Follow(Reader& r, const std::vector<Node>& tree) {
        int at = 0;
        while (tree[at].child[0] >= 0) at = tree[at].child[r.Bit()];
        return tree[at].child[1];
    }
    int Large(Reader& r, const std::vector<Node>* half, const int* special, unsigned long long code, int depth) {
        if (depth > 60 || nodes.size() > 200000) throw Bad();
        int me = static_cast<int>(nodes.size());
        nodes.push_back({{-1, 0}});
        if (r.Bit()) {
            int a = Large(r, half, special, code, depth + 1);
            int b = Large(r, half, special, code | 1ull << depth, depth + 1);
            nodes[me] = {{a, b}};
        } else {
            int v = Follow(r, half[0]);
            v |= Follow(r, half[1]) << 8;
            for (int i = 0; i < 3; i++)
                if (v == special[i]) recent[i] = me, v = 0;
            nodes[me].child[1] = v;
            codes[v] = code;
            lengths[v] = static_cast<BYTE>(depth);
        }
        return me;
    }
    void Load(Reader& r) {
        codes.assign(65536, 0);
        lengths.assign(65536, 0);
        if (!r.Bit()) {
            nodes.push_back({{-1, 0}});
            return;
        }
        std::vector<Node> half[2];
        for (auto& h : half) {
            if (r.Bit()) {
                Small(r, h);
                if (r.Bit()) throw Bad();
            } else h.push_back({{-1, 0}});
        }
        int special[3];
        for (int& s : special) s = r.Get(16);
        Large(r, half, special, 0, 0);
        if (r.Bit()) throw Bad();
        for (int& i : recent)  // 编码表里没有的特殊叶子也要占一个位置，数值才能照常往后传
            if (i < 0) i = static_cast<int>(nodes.size()), nodes.push_back({{-1, 0}});
    }
    void Reset() {
        for (int i : recent)
            if (i >= 0) nodes[i].child[1] = 0;
    }
    int Next(Reader& r) {
        int at = 0;
        while (nodes[at].child[0] >= 0) at = nodes[at].child[r.Bit()];
        int v = nodes[at].child[1];
        auto value = [&](int i) -> int& { return nodes[recent[i]].child[1]; };
        if (recent[0] >= 0 && value(0) != v) value(2) = value(1), value(1) = value(0), value(0) = v;
        return v;
    }
};

struct Writer {
    Bytes& out;
    unsigned long long hold = 0;
    int held = 0;
    explicit Writer(Bytes& o) : out(o) {}
    void Put(const Coding& c, int value) {
        unsigned long long code = c.codes[value];
        int length = c.lengths[value];
        if (!length && c.nodes.size() > 1) throw Bad();
        for (int i = 0; i < length;) {
            int n = (std::min)(length - i, 8 - held);
            hold |= (code >> i & ((1ull << n) - 1)) << held;
            i += n;
            held += n;
            if (held == 8) out.push_back(static_cast<BYTE>(hold)), hold = 0, held = 0;
        }
    }
    void End() {
        if (held) out.push_back(static_cast<BYTE>(hold));
    }
};

void Decode(Reader r, Coding* trees, Bytes& frame, int w, int h) {
    for (int i = 0; i < 4; i++) trees[i].Reset();
    int blocks = (w / 4) * (h / 4), b = 0;
    while (b < blocks) {
        int type = trees[TYPE].Next(r), kind = type & 3, run = Run(type >> 2 & 63), extra = type >> 8;
        for (; run > 0 && b < blocks; run--, b++) {
            BYTE* p = &frame[static_cast<size_t>(b / (w / 4)) * 4 * w + (b % (w / 4)) * 4];
            if (kind == MONO) {
                int color = trees[MCLR].Next(r), map = trees[MMAP].Next(r);
                for (int i = 0; i < 16; i++) p[(i >> 2) * w + (i & 3)] = static_cast<BYTE>(map >> i & 1 ? color >> 8 : color);
            } else if (kind == FULL) {
                for (int y = 0; y < 4; y++) {
                    int right = trees[PIXEL].Next(r), left = trees[PIXEL].Next(r);
                    BYTE* q = p + static_cast<size_t>(y) * w;
                    q[0] = static_cast<BYTE>(left), q[1] = static_cast<BYTE>(left >> 8);
                    q[2] = static_cast<BYTE>(right), q[3] = static_cast<BYTE>(right >> 8);
                }
            } else if (kind == SOLID) {
                for (int y = 0; y < 4; y++) memset(p + static_cast<size_t>(y) * w, extra, 4);
            }
        }
    }
}

void Encode(const Bytes& now, const Bytes& last, int w, int h, const Coding* trees, Bytes& out) {
    Writer writer(out);
    int blocks = (w / 4) * (h / 4);
    struct Block { BYTE p[16]; int key; BYTE high, low; };
    std::vector<Block> all(blocks);
    for (int b = 0; b < blocks; b++) {
        Block& k = all[b];
        size_t at = static_cast<size_t>(b / (w / 4)) * 4 * w + (b % (w / 4)) * 4;
        bool same = true, two = true;
        for (int y = 0; y < 4; y++) {
            memcpy(k.p + y * 4, &now[at + static_cast<size_t>(y) * w], 4);
            same = same && !memcmp(k.p + y * 4, &last[at + static_cast<size_t>(y) * w], 4);
        }
        k.high = *std::max_element(k.p, k.p + 16);
        k.low = *std::min_element(k.p, k.p + 16);
        for (BYTE v : k.p) two = two && (v == k.high || v == k.low);
        k.key = same ? SKIP : k.high == k.low ? SOLID | k.high << 8 : two ? MONO : FULL;
    }
    for (int start = 0; start < blocks;) {
        int end = start, key = all[start].key;
        while (end < blocks && all[end].key == key) end++;
        while (start < end) {
            int left = end - start, index = (std::min)(58, left - 1);
            if (left >= 128)
                for (index = 59; index < 63 && Run(index + 1) <= left;) index++;
            writer.Put(trees[TYPE], key | index << 2);
            for (int stop = start + Run(index); start < stop; start++) {
                const Block& k = all[start];
                if ((key & 3) == MONO) {
                    int map = 0;
                    for (int i = 0; i < 16; i++) map |= (k.p[i] == k.high) << i;
                    writer.Put(trees[MCLR], k.high << 8 | k.low);
                    writer.Put(trees[MMAP], map);
                } else if ((key & 3) == FULL) {
                    for (int y = 0; y < 4; y++) {
                        const BYTE* q = k.p + y * 4;
                        writer.Put(trees[PIXEL], q[2] | q[3] << 8);
                        writer.Put(trees[PIXEL], q[0] | q[1] << 8);
                    }
                }
            }
        }
    }
    writer.End();
}

}  // namespace

bool RebuildVideo(const Bytes& a, const Bytes& c, Bytes& out) try {
    int w = static_cast<int>(U32(a, 4)), h = static_cast<int>(U32(a, 8)), count = static_cast<int>(U32(a, 12));
    if (a.size() < HEADER || memcmp(a.data(), "SMK2", 4) || w % 4 || h % 4 || w <= 0 || h <= 0 || w > 1024 || h > 1024 || count <= 0 ||
        count > 100000 || U32(c, 0) != static_cast<DWORD>(w) || U32(c, 4) != static_cast<DWORD>(h) || U32(c, 8) != static_cast<DWORD>(count))
        return false;
    size_t old_trees = U32(a, 52), new_trees = U32(c, 12), step = static_cast<size_t>(w) * h;
    size_t tables = HEADER + 5 * static_cast<size_t>(count), marks = 32 + new_trees, pixels = marks + count;
    if (tables + old_trees > a.size() || pixels + step * count != c.size()) return false;
    Coding from[4], to[4];
    Reader old_bits(&a[tables], old_trees), new_bits(&c[32], new_trees);
    for (auto& t : from) t.Load(old_bits);
    for (auto& t : to) t.Load(new_bits);

    out.assign(a.begin(), a.begin() + tables);
    memcpy(&out[52], &c[12], 20);
    out.insert(out.end(), c.begin() + 32, c.begin() + 32 + new_trees);
    Bytes before(step), now(step), last(step);
    size_t at = tables + old_trees;
    for (int f = 0; f < count; f++) {
        DWORD entry = U32(a, HEADER + 4 * static_cast<size_t>(f));
        size_t size = entry & ~3u, head = at;
        BYTE type = a[HEADER + 4 * static_cast<size_t>(count) + f];
        if (at + size > a.size()) return false;
        if (type & 1) head += a.at(head) * 4;
        for (int track = 1; track < 8; track++)
            if (type >> track & 1) head += U32(a, head);
        if (head > at + size) return false;
        Decode(Reader(a.data() + head, at + size - head), from, before, w, h);
        now = before;
        const BYTE *p = &c[pixels + step * f], mark = c[marks + f];
        for (size_t i = 0; i < step; i++)
            if (p[i] != mark) now[i] = p[i];
        size_t start = out.size();
        out.insert(out.end(), a.begin() + at, a.begin() + head);
        Encode(now, last, w, h, to, out);
        while ((out.size() - start) % 4) out.push_back(0);
        DWORD wrote = static_cast<DWORD>(out.size() - start) | (entry & 3);
        memcpy(&out[HEADER + 4 * static_cast<size_t>(f)], &wrote, 4);
        std::swap(last, now);
        at += size;
    }
    out.insert(out.end(), a.begin() + at, a.end());
    return true;
} catch (const Bad&) {
    return false;
} catch (const std::exception&) {
    return false;
}

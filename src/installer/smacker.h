// 重建 Smacker 2 视频：解开原版画面，换上改过的像素，再按给定的编码表写回去。
#pragma once
#include <windows.h>
#include <vector>

using Bytes = std::vector<BYTE>;

// change：宽高和帧数之后，依次是新头部的五个长度值、编码表、每帧的占位值，最后是画面（占位值表示没有改动）
bool RebuildVideo(const Bytes& original, const Bytes& change, Bytes& out);

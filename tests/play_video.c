/* 用程序自带的 Smacker 解码代码逐帧解码视频，写出每帧画面、调色板的校验和，以及声音总量。
   用法：play_video <视频> <输出> */
#include <stdio.h>
#include <stdint.h>
#include "smack.h"

static uint32_t sum(uint32_t hash, const uint8_t *data, uint32_t size)
{
    uint32_t i;
    for (i = 0; i < size; i++) hash = (hash ^ data[i]) * 16777619u;
    return hash;
}

int main(int argc, char **argv)
{
    FILE *in, *out;
    SmackStruct *smack;
    SmackFrame *frame;
    uint32_t i, audio;

    if (argc != 3 || (in = fopen(argv[1], "rb")) == NULL || (out = fopen(argv[2], "w")) == NULL) return 2;
    smack = SmackOpen(in);
    if (smack == NULL) return 3;
    frame = SmackAllocateFrame(smack, NULL, 0, 0, smack->AudioSize[0] != 0, 0, 0, 0);
    if (frame == NULL) return 4;
    for (i = 0, audio = 0; i < smack->Frames; i++)
    {
        uint32_t color, hash = 2166136261u;
        SmackDecodeFrame(smack, frame, frame, smack->AudioSize[0] ? 0 : -1);
        if (SmackError() != SM_OK) { fprintf(stderr, "frame %u error %d\n", i, SmackError()); return 5; }
        for (color = 0; color < 256; color++) hash = sum(hash, (uint8_t *)&(*frame->Palette)[color], 3);
        audio += frame->AudioLength;
        fprintf(out, "%08x %08x %u\n", sum(2166136261u, frame->Video, smack->PaddedWidth * smack->PaddedHeight), hash, audio);
        SmackNextFrame(smack);
    }
    SmackDeallocateFrame(frame);
    SmackClose(smack);
    fclose(out);
    return 0;
}

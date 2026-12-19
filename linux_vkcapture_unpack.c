#include <stddef.h>
#include <stdint.h>

/* 将小端 BGRx 帧（4B/px）单遍解包为 RGB24（3B/px）。 */
void unpack_bgrx_to_rgb(const uint8_t *src, int stride, uint8_t *dst, int w, int h) {
    if (!src || !dst || w <= 0 || h <= 0 || stride < w * 4) {
        return;
    }
    for (int y = 0; y < h; y++) {
        const uint8_t *row = src + (size_t)y * (size_t)stride;
        uint8_t *out = dst + (size_t)y * (size_t)w * 3;
        for (int x = 0; x < w; x++) {
            out[x * 3 + 0] = row[x * 4 + 2];
            out[x * 3 + 1] = row[x * 4 + 1];
            out[x * 3 + 2] = row[x * 4 + 0];
        }
    }
}

/* 将小端 2101010 帧（4B/px）单遍解包为 RGB24（3B/px）。
 * swap_rb == 0: AB30/XB30 (R[9:0] G[19:10] B[29:20])
 * swap_rb != 0: AR30/XR30 (B[9:0] G[19:10] R[29:20])
 */
void unpack_2101010_to_rgb(const uint8_t *src, int stride, uint8_t *dst, int w, int h, int swap_rb) {
    if (!src || !dst || w <= 0 || h <= 0 || stride < w * 4) {
        return;
    }
    if (!swap_rb) {
        for (int y = 0; y < h; y++) {
            const uint32_t *row = (const uint32_t *)(src + (size_t)y * (size_t)stride);
            uint8_t *out = dst + (size_t)y * (size_t)w * 3;
            for (int x = 0; x < w; x++) {
                uint32_t p = row[x];
                out[x * 3 + 0] = (uint8_t)(p >> 2);
                out[x * 3 + 1] = (uint8_t)(p >> 12);
                out[x * 3 + 2] = (uint8_t)(p >> 22);
            }
        }
    } else {
        for (int y = 0; y < h; y++) {
            const uint32_t *row = (const uint32_t *)(src + (size_t)y * (size_t)stride);
            uint8_t *out = dst + (size_t)y * (size_t)w * 3;
            for (int x = 0; x < w; x++) {
                uint32_t p = row[x];
                out[x * 3 + 0] = (uint8_t)(p >> 22);
                out[x * 3 + 1] = (uint8_t)(p >> 12);
                out[x * 3 + 2] = (uint8_t)(p >> 2);
            }
        }
    }
}

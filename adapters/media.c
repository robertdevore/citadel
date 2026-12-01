#include "media.h"
#include "crypto.h"

#include <inttypes.h>
#include <math.h>
#include <sodium.h>
#include <stdlib.h>
#include <string.h>

#define ENTRY_LIMIT 4096
#define TRACK_LIMIT 32
#define WAVE_PREVIEW_BYTES (300U * 1024U)
#define WAVE_HEADER_BYTES 44U
#define WAVE_PREVIEW_SECONDS 3U

struct media_view {
    const unsigned char *bytes;
    size_t size;
    int sampled;
};

struct box {
    const unsigned char *type;
    size_t payload, end;
};

static int tag(const unsigned char *bytes, const char *name) { return !memcmp(bytes, name, 4); }

static uint16_t little16(const unsigned char *p) {
    return (uint16_t)(p[0] | (uint16_t)p[1] << 8);
}

static uint32_t little32(const unsigned char *p) {
    return little16(p) | (uint32_t)little16(p + 2) << 16;
}

static uint32_t big32(const unsigned char *p) {
    return (uint32_t)p[0] << 24 | (uint32_t)p[1] << 16 | (uint32_t)p[2] << 8 | p[3];
}

static uint64_t big64(const unsigned char *p) {
    return (uint64_t)big32(p) << 32 | big32(p + 4);
}

void media_sample_header(unsigned char header[8], size_t size) {
    uint64_t value = size;
    for (size_t i = 8; i > 0; --i) {
        header[i - 1] = (unsigned char)value;
        value >>= 8;
    }
}

static const unsigned char *span(const struct media_view *view, size_t offset, size_t length) {
    if (offset > view->size || length > view->size - offset) return NULL;
    if (!view->sampled || view->size <= 2 * MEDIA_EDGE) return view->bytes + offset;
    if (offset < MEDIA_EDGE && length <= MEDIA_EDGE - offset) return view->bytes + offset;
    size_t tail = view->size - MEDIA_EDGE;
    if (offset >= tail) return view->bytes + MEDIA_EDGE + (offset - tail);
    return NULL;
}

static int emit(FILE *output, const char *part, const char *text) {
    return print_encoded(output, (const unsigned char *)part, strlen(part)) &&
        fputc(',', output) != EOF && print_encoded(output, (const unsigned char *)text, strlen(text));
}

struct wave_format {
    unsigned codec, channels, sample_rate, bits, block;
};

struct wave_source {
    struct wave_format format;
    size_t data_offset, data_size;
};

static int wave_format(const unsigned char *fmt, size_t size, struct wave_format *out) {
    if (size < 16) return 0;
    out->codec = little16(fmt);
    out->channels = little16(fmt + 2);
    out->sample_rate = little32(fmt + 4);
    out->block = little16(fmt + 12);
    out->bits = little16(fmt + 14);
    if (out->codec == 0xfffe) {
        static const unsigned char wave_guid_tail[] = {
            0x00, 0x00, 0x00, 0x00, 0x10, 0x00, 0x80, 0x00, 0x00, 0xaa, 0x00, 0x38, 0x9b, 0x71
        };
        if (size < 40 || little16(fmt + 16) < 22 || little16(fmt + 16) > size - 18 ||
            !little16(fmt + 18) || little16(fmt + 18) > out->bits ||
            memcmp(fmt + 26, wave_guid_tail, sizeof wave_guid_tail) != 0) return 0;
        out->codec = little16(fmt + 24);
    }
    if (out->codec == 1) {
        if (out->bits != 8 && out->bits != 16 && out->bits != 24 && out->bits != 32) return 0;
    } else if (out->codec == 3) {
        if (out->bits != 32 && out->bits != 64) return 0;
    } else {
        return 0;
    }
    return out->channels != 0 && out->sample_rate != 0 &&
        out->block == out->channels * (out->bits / 8) &&
        little32(fmt + 8) == (uint64_t)out->sample_rate * out->block;
}

static int read_wave(const struct media_view *view, struct wave_source *source) {
    const unsigned char *header = span(view, 0, 12);
    if (header == NULL || !tag(header, "RIFF") || !tag(header + 8, "WAVE") || little32(header + 4) != view->size - 8) {
        return 0;
    }
    int data_seen = 0;
    unsigned entries = 0;
    for (size_t offset = 12; offset < view->size;) {
        const unsigned char *chunk = span(view, offset, 8);
        if (chunk == NULL || ++entries > ENTRY_LIMIT) return 0;
        uint32_t size = little32(chunk + 4);
        size_t payload = offset + 8;
        size_t padded = (size_t)size + (size & 1U);
        if (padded > view->size - payload) return 0;
        if (tag(chunk, "fmt ")) {
            const unsigned char *bytes = span(view, payload, size < 40 ? size : 40);
            if (source->format.codec || bytes == NULL || !wave_format(bytes, size, &source->format)) return 0;
        } else if (tag(chunk, "data")) {
            if (data_seen) return 0;
            data_seen = 1;
            source->data_offset = payload;
            source->data_size = size;
        }
        offset = payload + padded;
    }
    return source->format.codec && data_seen && source->data_size % source->format.block == 0;
}

static int wave_metadata(const struct media_view *view, FILE *output) {
    struct wave_source source = {0};
    if (!read_wave(view, &source)) return 0;
    struct wave_format format = source.format;
    uint64_t frames = source.data_size / format.block;
    uint64_t duration = frames * 1000 / format.sample_rate;
    char text[256];
    int written = snprintf(text, sizeof text,
        "Container: RIFF WAVE\nEncoding: %s\nDuration: %" PRIu64 " ms\nChannels: %u\n"
        "Sample rate: %u Hz\nBits per sample: %u\nSample frames: %" PRIu64,
        format.codec == 1 ? "PCM" : "IEEE float", duration, format.channels, format.sample_rate, format.bits, frames);
    return written > 0 && (size_t)written < sizeof text && emit(output, "Audio metadata", text);
}

int wave_preview_start(const char *format, size_t *start) {
    const char prefix[] = "wave-preview-";
    if (strncmp(format, prefix, sizeof prefix - 1) != 0) return 0;
    const char *number = format + sizeof prefix - 1;
    size_t digits = strlen(number);
    if (digits == 0 || digits > 8 || strspn(number, "0123456789") != digits) return 0;
    *start = (size_t)strtoul(number, NULL, 10);
    return 1;
}

static void put_little16(unsigned char *p, uint16_t value) {
    p[0] = (unsigned char)value;
    p[1] = (unsigned char)(value >> 8);
}

static void put_little32(unsigned char *p, uint32_t value) {
    put_little16(p, (uint16_t)value);
    put_little16(p + 2, (uint16_t)(value >> 16));
}

static uint16_t preview_sample(const unsigned char *sample, const struct wave_format *format) {
    if (format->codec == 1) {
        if (format->bits == 8) return (uint16_t)(sample[0] ^ 0x80U) << 8;
        return little16(sample + format->bits / 8 - 2);
    }
    uint32_t low = little32(sample);
    double value;
    if (format->bits == 32) {
        float single;
        memcpy(&single, &low, sizeof single);
        value = single;
    } else {
        uint64_t bits = low | (uint64_t)little32(sample + 4) << 32;
        memcpy(&value, &bits, sizeof value);
    }
    if (isnan(value)) return 0;
    if (value >= 1.0) return 32767;
    if (value <= -1.0) return 32768U;
    return (uint16_t)(int16_t)(value * 32767.0);
}

int render_wave_preview(const unsigned char *bytes, size_t length, size_t start, FILE *output) {
    struct media_view view = {bytes, length, 0};
    struct wave_source source = {0};
    if (!read_wave(&view, &source)) return 0;
    const struct wave_format *format = &source.format;
    if (format->channels > 2 || format->sample_rate < 8000 || format->sample_rate > 96000) return 0;
    size_t total = source.data_size / format->block;
    if (start >= total) return 0;
    size_t block = 2 * format->channels;
    size_t window = (WAVE_PREVIEW_BYTES - WAVE_HEADER_BYTES) / block;
    if (window > format->sample_rate * WAVE_PREVIEW_SECONDS) window = format->sample_rate * WAVE_PREVIEW_SECONDS;
    size_t frames = total - start < window ? total - start : window;
    size_t payload = frames * block;
    unsigned char *wave = malloc(WAVE_HEADER_BYTES + payload);
    if (!wave) return 0;
    memcpy(wave, "RIFF\0\0\0\0WAVEfmt \x10\0\0\0\1\0\0\0", 24);
    put_little32(wave + 4, (uint32_t)(36 + payload));
    put_little16(wave + 22, (uint16_t)format->channels);
    put_little32(wave + 24, format->sample_rate);
    put_little32(wave + 28, (uint32_t)(format->sample_rate * block));
    put_little16(wave + 32, (uint16_t)block);
    put_little16(wave + 34, 16);
    memcpy(wave + 36, "data", 4);
    put_little32(wave + 40, (uint32_t)payload);
    const unsigned char *sample = bytes + source.data_offset + start * format->block;
    for (size_t offset = WAVE_HEADER_BYTES; offset < WAVE_HEADER_BYTES + payload; offset += 2) {
        put_little16(wave + offset, preview_sample(sample, format));
        sample += format->bits / 8;
    }
    int ok = fprintf(output, "%u,%zu,%zu,%zu,%zu,", format->sample_rate, start, start + frames, total, window) > 0 &&
        print_encoded(output, wave, WAVE_HEADER_BYTES + payload) && fflush(output) == 0;
    sodium_memzero(wave, WAVE_HEADER_BYTES + payload);
    free(wave);
    return ok;
}

static int next_box(const struct media_view *view, size_t offset, size_t end, struct box *out, unsigned *entries) {
    if (end - offset < 8 || ++*entries > ENTRY_LIMIT) return 0;
    const unsigned char *base = span(view, offset, 8);
    if (base == NULL) return 0;
    uint64_t size = big32(base);
    size_t header = 8;
    if (size == 1) {
        if (end - offset < 16) return 0;
        const unsigned char *extended = span(view, offset + 8, 8);
        if (extended == NULL) return 0;
        size = big64(extended);
        header = 16;
    } else if (size == 0) {
        size = end - offset;
    }
    if (size < header || size > end - offset) return 0;
    *out = (struct box){base + 4, offset + header, offset + (size_t)size};
    return 1;
}

static const unsigned char *box_bytes(const struct media_view *view, const struct box *box, size_t size) {
    if (size > box->end - box->payload) return NULL;
    return span(view, box->payload, size);
}

struct movie {
    uint64_t duration;
    uint32_t timescale;
    unsigned videos, audios, tracks;
};

struct track {
    uint32_t width, height;
    int handler_seen;
    unsigned kind;
};

static int movie_timing(const struct media_view *view, const struct box *box, struct movie *movie) {
    const unsigned char *header = box_bytes(view, box, 4);
    if (header == NULL || movie->timescale || header[0] > 1) return 0;
    int long_fields = header[0] == 1;
    const unsigned char *p = box_bytes(view, box, long_fields ? 112 : 100);
    if (p == NULL) return 0;
    movie->timescale = big32(p + (long_fields ? 20 : 12));
    movie->duration = long_fields ? big64(p + 24) : big32(p + 16);
    if (movie->duration == (long_fields ? UINT64_MAX : UINT32_MAX)) movie->duration = 0;
    return movie->timescale != 0 && movie->duration <= UINT64_MAX / 1000;
}

static int track_dimensions(const struct media_view *view, const struct box *box, struct track *track) {
    const unsigned char *header = box_bytes(view, box, 4);
    if (header == NULL || header[0] > 1) return 0;
    size_t fields = header[0] == 1 ? 96 : 84;
    const unsigned char *p = box_bytes(view, box, fields);
    if (p == NULL || big32(p + (header[0] == 1 ? 20 : 12)) == 0) return 0;
    track->width = big32(p + fields - 8) >> 16;
    track->height = big32(p + fields - 4) >> 16;
    return 1;
}

static int media_handler(const struct media_view *view, const struct box *media, struct track *track, unsigned *entries) {
    for (size_t offset = media->payload; offset < media->end;) {
        struct box child;
        if (!next_box(view, offset, media->end, &child, entries)) return 0;
        if (tag(child.type, "hdlr")) {
            const unsigned char *handler = box_bytes(view, &child, 24);
            if (handler == NULL || handler[0] != 0 || track->handler_seen) return 0;
            if (tag(handler + 8, "vide")) track->kind = 1;
            if (tag(handler + 8, "soun")) track->kind = 2;
            track->handler_seen = 1;
        }
        offset = child.end;
    }
    return track->handler_seen;
}

static int collect_track(const struct media_view *view, const struct box *box, struct track *track, unsigned *entries) {
    int dimensions = 0, handler = 0;
    for (size_t offset = box->payload; offset < box->end;) {
        struct box child;
        if (!next_box(view, offset, box->end, &child, entries)) return 0;
        if (tag(child.type, "tkhd")) {
            if (dimensions || !track_dimensions(view, &child, track)) return 0;
            dimensions = 1;
        } else if (tag(child.type, "mdia")) {
            if (handler || !media_handler(view, &child, track, entries)) return 0;
            handler = 1;
        }
        offset = child.end;
    }
    return dimensions && handler;
}

static int movie_atoms(const struct media_view *view, const struct box *moov, struct movie *movie,
                       struct track tracks[TRACK_LIMIT], unsigned *entries) {
    for (size_t offset = moov->payload; offset < moov->end;) {
        struct box child;
        if (!next_box(view, offset, moov->end, &child, entries)) return 0;
        if (tag(child.type, "mvhd")) {
            if (!movie_timing(view, &child, movie)) return 0;
        } else if (tag(child.type, "trak")) {
            if (movie->tracks == TRACK_LIMIT || !collect_track(view, &child, &tracks[movie->tracks], entries)) return 0;
            switch (tracks[movie->tracks++].kind) {
                case 1: ++movie->videos; break;
                case 2: ++movie->audios; break;
            }
        }
        offset = child.end;
    }
    return movie->timescale != 0 && (movie->videos || movie->audios);
}

static int movie_metadata(const struct media_view *view, const char *format, FILE *output) {
    struct movie movie = {0};
    struct track tracks[TRACK_LIMIT] = {0};
    int file_type = 0, quicktime_brand = 0, payload = 0, metadata = 0;
    unsigned entries = 0;
    for (size_t offset = 0; offset < view->size;) {
        struct box box;
        if (!next_box(view, offset, view->size, &box, &entries)) return 0;
        if (tag(box.type, "ftyp")) {
            const unsigned char *brand = box_bytes(view, &box, 8);
            if (file_type || brand == NULL || (box.end - box.payload) % 4 != 0) return 0;
            file_type = 1;
            quicktime_brand = tag(brand, "qt  ");
        } else if (tag(box.type, "mdat")) {
            if (box.end > box.payload) payload = 1;
        } else if (tag(box.type, "moov")) {
            if (metadata || !movie_atoms(view, &box, &movie, tracks, &entries)) return 0;
            metadata = 1;
        }
        offset = box.end;
    }
    int allow_unbranded = strcmp(format, "mov") == 0;
    int audio_only = strcmp(format, "m4a") == 0;
    if (!metadata || !payload || (!allow_unbranded && !file_type) || (audio_only && (!movie.audios || movie.videos))) return 0;

    char duration[40], text[224];
    if (!movie.duration) {
        strcpy(duration, "undeclared");
    } else {
        snprintf(duration, sizeof duration, "%" PRIu64 " ms", movie.duration * 1000 / movie.timescale);
    }
    int written = snprintf(text, sizeof text,
        "Container: %s\nDeclared duration: %s\nMovie timescale: %" PRIu32 "\nVideo tracks: %u\nAudio tracks: %u",
        quicktime_brand || !file_type ? "QuickTime movie" : "MP4", duration, movie.timescale, movie.videos, movie.audios);
    if (written <= 0 || (size_t)written >= sizeof text || !emit(output, "Container metadata", text)) return 0;
    for (unsigned i = 0; i < movie.tracks; ++i) {
        const struct track *track = &tracks[i];
        if (!track->kind) continue;
        char name[32];
        snprintf(name, sizeof name, "Track %02u metadata", i + 1);
        if (track->kind == 1 && track->width && track->height) {
            written = snprintf(text, sizeof text, "Track type: Video\nDisplay width: %" PRIu32 " px\nDisplay height: %" PRIu32 " px",
                               track->width, track->height);
        } else {
            written = snprintf(text, sizeof text, "Track type: %s", track->kind == 1 ? "Video" : "Audio");
        }
        if (written <= 0 || (size_t)written >= sizeof text || fputc(';', output) == EOF || !emit(output, name, text)) return 0;
    }
    return 1;
}

int media_format(const char *format) {
    return !strcmp(format, "wav") || !strcmp(format, "wave") ||
        !strcmp(format, "mp4") || !strcmp(format, "mov") || !strcmp(format, "m4a");
}

int collect_media(const char *format, const unsigned char *sample, size_t length, FILE *output) {
    if (length < 8) return 0;
    uint64_t size = big64(sample);
    if (size > MAX_OBJECT || length - 8 != (size < 2 * MEDIA_EDGE ? size : 2 * MEDIA_EDGE)) return 0;
    struct media_view view = {sample + 8, (size_t)size, 1};
    int wave = !strcmp(format, "wav") || !strcmp(format, "wave");
    int ok = wave ? wave_metadata(&view, output) : movie_metadata(&view, format, output);
    return ok && fflush(output) == 0;
}

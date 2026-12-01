#include "media.h"
#include "crypto.h"

#include <inttypes.h>
#include <string.h>

#define ENTRY_LIMIT 4096
#define TRACK_LIMIT 32

struct media_view {
    const unsigned char *bytes;
    size_t size;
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
    if (view->size <= 2 * MEDIA_EDGE) return view->bytes + offset;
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

static int wave_metadata(const struct media_view *view, FILE *output) {
    const unsigned char *header = span(view, 0, 12);
    if (header == NULL || !tag(header, "RIFF") || !tag(header + 8, "WAVE") || little32(header + 4) != view->size - 8) {
        return 0;
    }
    struct wave_format format = {0};
    size_t data_size = 0;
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
            if (format.codec || bytes == NULL || !wave_format(bytes, size, &format)) return 0;
        } else if (tag(chunk, "data")) {
            if (data_seen) return 0;
            data_seen = 1;
            data_size = size;
        }
        offset = payload + padded;
    }
    if (!format.codec || !data_seen || data_size % format.block != 0) return 0;
    uint64_t frames = data_size / format.block;
    uint64_t duration = frames * 1000 / format.sample_rate;
    char text[256];
    int written = snprintf(text, sizeof text,
        "Container: RIFF WAVE\nEncoding: %s\nDuration: %" PRIu64 " ms\nChannels: %u\n"
        "Sample rate: %u Hz\nBits per sample: %u\nSample frames: %" PRIu64,
        format.codec == 1 ? "PCM" : "IEEE float", duration, format.channels, format.sample_rate, format.bits, frames);
    return written > 0 && (size_t)written < sizeof text && emit(output, "Audio metadata", text);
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
    struct media_view view = {sample + 8, (size_t)size};
    int wave = !strcmp(format, "wav") || !strcmp(format, "wave");
    int ok = wave ? wave_metadata(&view, output) : movie_metadata(&view, format, output);
    return ok && fflush(output) == 0;
}

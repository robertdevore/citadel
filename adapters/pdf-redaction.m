#import <Foundation/Foundation.h>
#include <sodium.h>
#include <stdlib.h>
#include <string.h>
#include <zlib.h>

#include "crypto.h"
#include "pdf.h"

enum { PAGE_LIMIT = 8, REGION_LIMIT = 24, UNITS = 10000, EDGE = 576, FILE_LIMIT = 256 * 1024 };
static const char prefix[] = "pdf-mask-";

struct region { size_t page, x, y, width, height; };

int pdf_mask_format(const char *format) {
    size_t length = strlen(format);
    return length > sizeof(prefix) && length <= 768 && strncmp(format, prefix, sizeof(prefix) - 1) == 0;
}

static int read_unit(const char **cursor, size_t *value) {
    size_t digits = 0;
    *value = 0;
    while (**cursor >= '0' && **cursor <= '9') {
        if (++digits > 5) return 0;
        *value = *value * 10 + (size_t)(**cursor - '0');
        ++*cursor;
    }
    return digits != 0 && *value <= UNITS;
}

static int read_regions(const char *format, size_t *preview, struct region regions[REGION_LIMIT], size_t *count) {
    const char *cursor = format + sizeof(prefix) - 1;
    *count = 0;
    if (!read_unit(&cursor, preview) || *preview > PAGE_LIMIT || *cursor != ';') return 0;
    while (*cursor != '\0') {
        if (*cursor++ != ';' || *count >= REGION_LIMIT) return 0;
        struct region region;
        if (!read_unit(&cursor, &region.page) || *cursor++ != ',' || region.page == 0 || region.page > PAGE_LIMIT ||
            !read_unit(&cursor, &region.x) || *cursor++ != ',' ||
            !read_unit(&cursor, &region.y) || *cursor++ != ',' ||
            !read_unit(&cursor, &region.width) || *cursor++ != ',' || !read_unit(&cursor, &region.height) ||
            region.width == 0 || region.height == 0 || region.x + region.width > UNITS || region.y + region.height > UNITS) return 0;
        regions[(*count)++] = region;
    }
    return *count != 0;
}

static CGImageRef masked_image(CGPDFPageRef page, size_t number, const struct region *regions, size_t count) {
    CGImageRef original = draw_pdf_page(page, EDGE);
    if (!original) return NULL;
    size_t width = CGImageGetWidth(original), height = CGImageGetHeight(original);
    CGColorSpaceRef colors = CGColorSpaceCreateDeviceRGB();
    CGContextRef bitmap = colors ? CGBitmapContextCreate(NULL, width, height, 8, 0, colors,
        kCGBitmapByteOrder32Big | (CGBitmapInfo)kCGImageAlphaNoneSkipLast) : NULL;
    if (colors) CGColorSpaceRelease(colors);
    if (!bitmap) { CGImageRelease(original); return NULL; }
    CGContextDrawImage(bitmap, CGRectMake(0, 0, width, height), original);
    CGImageRelease(original);
    CGContextSetShouldAntialias(bitmap, false);
    CGContextSetRGBFillColor(bitmap, 0, 0, 0, 1);
    for (size_t i = 0; i < count; ++i) {
        struct region region = regions[i];
        if (region.page != number) continue;
        size_t left = region.x * width / UNITS;
        size_t right = ((region.x + region.width) * width + UNITS - 1) / UNITS;
        size_t top = region.y * height / UNITS;
        size_t bottom = ((region.y + region.height) * height + UNITS - 1) / UNITS;
        CGContextFillRect(bitmap, CGRectMake(left, height - bottom, right - left, bottom - top));
    }
    CGImageRef image = CGBitmapContextCreateImage(bitmap);
    CGContextRelease(bitmap);
    return image;
}

static void append(NSMutableData *pdf, NSString *line) {
    [pdf appendData:[line dataUsingEncoding:NSASCIIStringEncoding]];
}

static NSData *compress_pixels(CGImageRef image) {
    size_t width = CGImageGetWidth(image), height = CGImageGetHeight(image);
    size_t stride = CGImageGetBytesPerRow(image), row = 1 + width * 3;
    size_t length = row * height;
    CFDataRef rgba = CGDataProviderCopyData(CGImageGetDataProvider(image));
    if (!rgba) return nil;
    unsigned char *filtered = malloc(length);
    if (!filtered || (size_t)CFDataGetLength(rgba) < stride * height) {
        free(filtered);
        CFRelease(rgba);
        return nil;
    }
    const unsigned char *pixels = CFDataGetBytePtr(rgba);
    for (size_t y = 0; y < height; ++y) {
        unsigned char *scan = filtered + y * row;
        scan[0] = 2; // PNG Up predictor, applied to the already masked RGB bytes.
        for (size_t x = 0; x < width; ++x) {
            size_t offset = y * stride + x * 4;
            for (size_t channel = 0; channel < 3; ++channel) {
                unsigned char above = y != 0 ? pixels[offset - stride + channel] : 0;
                scan[1 + x * 3 + channel] = pixels[offset + channel] - above;
            }
        }
    }
    CFRelease(rgba);
    NSMutableData *compressed = [NSMutableData dataWithLength:FILE_LIMIT];
    uLongf written = FILE_LIMIT;
    int result = compress2(compressed.mutableBytes, &written, filtered, length, Z_BEST_SPEED);
    free(filtered);
    if (result != Z_OK) return nil;
    compressed.length = written;
    return compressed;
}

static int append_page(NSMutableData *pdf, NSUInteger *offsets, size_t index, CGImageRef image) {
    NSData *compressed = compress_pixels(image);
    if (!compressed || pdf.length + compressed.length > FILE_LIMIT) return 0;
    size_t page = 3 + index * 3, pixels = page + 1, contents = page + 2;
    size_t width = CGImageGetWidth(image), height = CGImageGetHeight(image);
    offsets[page] = pdf.length;
    append(pdf, [NSString stringWithFormat:@"%zu 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %zu %zu] "
        "/Resources << /XObject << /Image %zu 0 R >> >> /Contents %zu 0 R >>\nendobj\n", page, width, height, pixels, contents]);
    offsets[pixels] = pdf.length;
    append(pdf, [NSString stringWithFormat:@"%zu 0 obj\n<< /Type /XObject /Subtype /Image /Width %zu /Height %zu "
        "/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /FlateDecode /DecodeParms "
        "<< /Predictor 15 /Colors 3 /BitsPerComponent 8 /Columns %zu >> /Length %zu >>\nstream\n",
        pixels, width, height, width, (size_t)compressed.length]);
    [pdf appendData:compressed];
    append(pdf, @"\nendstream\nendobj\n");
    NSString *drawing = [NSString stringWithFormat:@"q %zu 0 0 %zu 0 0 cm /Image Do Q\n", width, height];
    offsets[contents] = pdf.length;
    append(pdf, [NSString stringWithFormat:@"%zu 0 obj\n<< /Length %zu >>\nstream\n%@endstream\nendobj\n",
                                           contents, (size_t)drawing.length, drawing]);
    return pdf.length <= FILE_LIMIT;
}

static NSData *build_pdf(CGPDFDocumentRef source, size_t pages, const struct region *regions, size_t count) {
    NSMutableData *pdf = [NSMutableData data];
    NSUInteger offsets[3 + 3 * PAGE_LIMIT] = {0};
    append(pdf, @"%PDF-1.4\n");
    offsets[1] = pdf.length;
    append(pdf, @"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n");
    offsets[2] = pdf.length;
    append(pdf, [NSString stringWithFormat:@"2 0 obj\n<< /Type /Pages /Count %zu /Kids [", pages]);
    for (size_t i = 0; i < pages; ++i) append(pdf, [NSString stringWithFormat:@"%zu 0 R ", 3 + i * 3]);
    append(pdf, @"] >>\nendobj\n");
    for (size_t i = 0; i < pages; ++i) {
        @autoreleasepool {
            CGPDFPageRef page = CGPDFDocumentGetPage(source, i + 1);
            CGImageRef image = page ? masked_image(page, i + 1, regions, count) : NULL;
            if (!image) return nil;
            int ok = append_page(pdf, offsets, i, image);
            CGImageRelease(image);
            if (!ok) return nil;
        }
    }
    size_t objects = 3 + 3 * pages;
    size_t xref = pdf.length;
    append(pdf, [NSString stringWithFormat:@"xref\n0 %zu\n0000000000 65535 f \n", objects]);
    for (size_t i = 1; i < objects; ++i) append(pdf, [NSString stringWithFormat:@"%010zu 00000 n \n", (size_t)offsets[i]]);
    append(pdf, [NSString stringWithFormat:@"trailer\n<< /Size %zu /Root 1 0 R >>\nstartxref\n%zu\n%%%%EOF\n", objects, xref]);
    return pdf.length <= FILE_LIMIT ? pdf : nil;
}

int redact_pdf(const unsigned char *data, size_t length, const char *format, FILE *output) {
    @autoreleasepool {
        struct region regions[REGION_LIMIT];
        size_t preview = 0, count = 0;
        if (!read_regions(format, &preview, regions, &count)) return 0;
        CGDataProviderRef provider = CGDataProviderCreateWithData(NULL, data, length, NULL);
        if (!provider) return 0;
        CGPDFDocumentRef source = CGPDFDocumentCreateWithProvider(provider);
        CGDataProviderRelease(provider);
        if (!source) return 0;
        size_t pages = CGPDFDocumentGetNumberOfPages(source);
        int valid = !CGPDFDocumentIsEncrypted(source) && pages > 0 && pages <= PAGE_LIMIT && preview <= pages;
        for (size_t i = 0; i < count; ++i) if (regions[i].page > pages) valid = 0;
        NSData *pdf = valid ? build_pdf(source, pages, regions, count) : nil;
        CGPDFDocumentRelease(source);
        if (!pdf) return 0;
        unsigned char digest[crypto_hash_sha256_BYTES];
        char hex[2 * sizeof(digest) + 1];
        crypto_hash_sha256(digest, pdf.bytes, pdf.length);
        sodium_bin2hex(hex, sizeof(hex), digest, sizeof(digest));
        fprintf(output, "%s,", hex);
        if (preview != 0) return raster_pdf_page(pdf.bytes, pdf.length, preview, output);
        fprintf(output, "%zu,", pages);
        print_encoded(output, pdf.bytes, pdf.length);
        return fflush(output) == 0 && !ferror(output);
    }
}

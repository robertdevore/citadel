#include "crypto.h"
#include "office.h"
#include "pdf.h"

#include <ImageIO/ImageIO.h>
#include <allheaders.h>
#include <mach-o/getsect.h>
#include <mach-o/ldsyms.h>
#include <signal.h>
#include <sodium.h>
#include <stdlib.h>
#include <string.h>
#include <tesseract/capi.h>
#include <unistd.h>

enum { INPUT_LIMIT = 16 * 1024 * 1024, TEXT_LIMIT = 64 * 1024, OCR_EDGE = 1536, OCR_PAGES = 4 };

static int emit_text(TessBaseAPI *engine, const char *part, size_t *used) {
    char *text = TessBaseAPIGetUTF8Text(engine);
    if (!text) return 0;
    size_t length = strnlen(text, TEXT_LIMIT + 1);
    int ok = length <= TEXT_LIMIT - *used;
    if (ok) {
        print_encoded(stdout, (const unsigned char *)part, strlen(part));
        fputc(',', stdout);
        if (length != 0) print_encoded(stdout, (const unsigned char *)text, length);
        *used += length;
        ok = !ferror(stdout);
    }
    sodium_memzero(text, length);
    TessDeleteText(text);
    return ok;
}

static int recognize(TessBaseAPI *engine, CGImageRef image, const char *part, size_t *used) {
    size_t width = CGImageGetWidth(image), height = CGImageGetHeight(image);
    if (width == 0 || height == 0 || width > OCR_EDGE || height > OCR_EDGE) return 0;
    CGColorSpaceRef space = CGColorSpaceCreateDeviceGray();
    if (!space) return 0;
    CGContextRef bitmap = CGBitmapContextCreate(NULL, width, height, 8, width, space, kCGImageAlphaNone);
    CGColorSpaceRelease(space);
    if (!bitmap) return 0;
    CGRect frame = CGRectMake(0, 0, width, height);
    CGContextSetGrayFillColor(bitmap, 1, 1);
    CGContextFillRect(bitmap, frame);
    CGContextDrawImage(bitmap, frame, image);
    unsigned char *pixels = CGBitmapContextGetData(bitmap);
    TessBaseAPISetImage(engine, pixels, (int)width, (int)height, 1, (int)width);
    TessBaseAPISetSourceResolution(engine, 150);
    int ok = emit_text(engine, part, used);
    sodium_memzero(pixels, width * height);
    CGContextRelease(bitmap);
    return ok;
}

static int recognize_pdf(TessBaseAPI *engine, const unsigned char *data, size_t length) {
    if (length < 5 || memcmp(data, "%PDF-", 5) != 0) return 0;
    CGDataProviderRef provider = CGDataProviderCreateWithData(NULL, data, length, NULL);
    if (!provider) return 0;
    CGPDFDocumentRef pdf = CGPDFDocumentCreateWithProvider(provider);
    CGDataProviderRelease(provider);
    if (!pdf) return 0;
    size_t pages = CGPDFDocumentGetNumberOfPages(pdf);
    size_t used = 0;
    int ok = !CGPDFDocumentIsEncrypted(pdf) && pages > 0 && pages <= OCR_PAGES;
    for (size_t page = 1; ok && page <= pages; ++page) {
        CGPDFPageRef source = CGPDFDocumentGetPage(pdf, page);
        CGImageRef image = source ? draw_pdf_page(source, OCR_EDGE) : NULL;
        if (!image) { ok = 0; break; }
        if (page > 1) fputc(';', stdout);
        char name[16];
        snprintf(name, sizeof(name), "Page %zu", page);
        ok = recognize(engine, image, name, &used);
        CGImageRelease(image);
    }
    CGPDFDocumentRelease(pdf);
    return ok;
}

static int jpeg_orientation(const unsigned char *data, size_t length) {
    int orientation = 1;
    CFDataRef bytes = CFDataCreateWithBytesNoCopy(NULL, data, (CFIndex)length, kCFAllocatorNull);
    if (!bytes) return orientation;
    CGImageSourceRef source = CGImageSourceCreateWithData(bytes, NULL);
    CFRelease(bytes);
    if (!source) return orientation;
    CFDictionaryRef properties = CGImageSourceCopyPropertiesAtIndex(source, 0, NULL);
    CFRelease(source);
    if (properties) {
        CFTypeRef value = CFDictionaryGetValue(properties, kCGImagePropertyOrientation);
        int tagged;
        if (value && CFGetTypeID(value) == CFNumberGetTypeID() &&
            CFNumberGetValue((CFNumberRef)value, kCFNumberIntType, &tagged) && tagged >= 1 && tagged <= 8)
            orientation = tagged;
        CFRelease(properties);
    }
    return orientation;
}

static int orient_jpeg(PIX **image, int orientation) {
    int clockwise_quarters = 0;
    if (orientation == 3) clockwise_quarters = 2;
    else if (orientation == 8) clockwise_quarters = 3;
    else if (orientation >= 5) clockwise_quarters = 1;
    if (clockwise_quarters) {
        PIX *rotated = pixRotateOrth(*image, clockwise_quarters);
        if (!rotated) return 0;
        pixDestroy(image);
        *image = rotated;
    }
    // The two diagonal reflections are a quarter-turn followed by one flip.
    if (orientation == 2 || orientation == 5) return pixFlipLR(*image, *image) != NULL;
    if (orientation == 4 || orientation == 7) return pixFlipTB(*image, *image) != NULL;
    return 1;
}

static int recognize_image(TessBaseAPI *engine, const unsigned char *data, size_t length, int expected) {
    int format = 0, width = 0, height = 0;
    if (length < 12 || pixReadHeaderMem(data, length, &format, &width, &height, NULL, NULL, NULL) != 0 ||
        expected != format || width < 1 || height < 1 || width > 4096 || height > 4096 ||
        (long)width * height > 12000000) return 0;
    int warnings = 0;
    PIX *source = format == IFF_PNG ? pixReadMemPng(data, length) : pixReadMemJpeg(data, length, 0, 1, &warnings, 0);
    if (!source) return 0;
    int ok = 0;
    if (warnings == 0 && pixGetWidth(source) == width && pixGetHeight(source) == height) {
        int edge = width > height ? width : height;
        PIX *image = edge > OCR_EDGE ? pixScale(source, (float)OCR_EDGE / edge, (float)OCR_EDGE / edge) : pixClone(source);
        if (image) {
            if (format != IFF_JFIF_JPEG || orient_jpeg(&image, jpeg_orientation(data, length))) {
                size_t used = 0;
                TessBaseAPISetImage2(engine, image);
                TessBaseAPISetSourceResolution(engine, 150);
                ok = emit_text(engine, "Image", &used);
            }
            pixDestroy(&image);
        }
    }
    pixDestroy(&source);
    return ok;
}

int main(int argc, char **argv) {
    if (argc != 2 || sodium_init() < 0) return 2;
    const char *format = argv[1];
    int pdf = strcmp(format, "ocr-pdf") == 0;
    int image_format = IFF_UNKNOWN;
    if (strcmp(format, "ocr-png") == 0) image_format = IFF_PNG;
    if (strcmp(format, "ocr-jpg") == 0) image_format = IFF_JFIF_JPEG;
    if (!pdf && image_format == IFF_UNKNOWN) return 2;
    signal(SIGALRM, SIG_DFL);
    alarm(7);
    if (!sandbox_document_worker(pdf || image_format == IFF_JFIF_JPEG)) return 2;
    unsigned long model_bytes = 0;
    const unsigned char *model = getsectiondata(&_mh_execute_header, "__DATA_CONST", "__citadel_ocr", &model_bytes);
    if (!model || model_bytes == 0 || model_bytes > INPUT_LIMIT) return 2;
    TessBaseAPI *engine = TessBaseAPICreate();
    if (!engine) return 2;
    int ok = 0;
    if (TessBaseAPIInit5(engine, (const char *)model, (int)model_bytes, "eng", OEM_LSTM_ONLY,
                         NULL, 0, NULL, NULL, 0, 0) == 0) {
        TessBaseAPISetPageSegMode(engine, PSM_AUTO);
        unsigned char *input = malloc(INPUT_LIMIT + 1);
        if (input) {
            size_t length = fread(input, 1, INPUT_LIMIT + 1, stdin);
            if (!ferror(stdin) && length > 0 && length <= INPUT_LIMIT) {
                ok = pdf ? recognize_pdf(engine, input, length) : recognize_image(engine, input, length, image_format);
            }
            sodium_memzero(input, length);
            free(input);
        }
    }
    TessBaseAPIDelete(engine);
    return ok && fflush(stdout) == 0 ? 0 : 1;
}

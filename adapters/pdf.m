#import <PDFKit/PDFKit.h>
#import <ImageIO/ImageIO.h>

#include <dlfcn.h>
#include <math.h>
#include <string.h>

#include "crypto.h"
#include "pdf.h"

static Class pdf_document;

enum { RASTER_EDGE = 576, RASTER_FALLBACK_EDGE = 304, RASTER_PNG_LIMIT = 300 * 1024 };

int load_pdf_processor(void) {
    void *framework = dlopen("/System/Library/Frameworks/PDFKit.framework/Versions/A/PDFKit",
                             RTLD_LOCAL | RTLD_LAZY);
    if (!framework) return 0;
    pdf_document = NSClassFromString(@"PDFDocument");
    return pdf_document != Nil;
}

int collect_pdf_pages(const unsigned char *data, size_t length, FILE *output) {
    @autoreleasepool {
        NSData *input = [NSData dataWithBytesNoCopy:(void *)data length:length freeWhenDone:NO];
        PDFDocument *document = [[pdf_document alloc] initWithData:input];
        if (!document || document.isEncrypted) return 0;
        NSUInteger pages = document.pageCount;
        if (pages == 0 || pages > PDF_PAGE_LIMIT) return 0;
        size_t total = 0;
        for (NSUInteger index = 0; index < pages; ++index) {
            @autoreleasepool {
                PDFPage *page = [document pageAtIndex:index];
                if (!page) return 0;
                NSString *text = page.string ?: @"";
                if (text.length > 131072 - total) return 0;
                NSData *utf8 = [text dataUsingEncoding:NSUTF8StringEncoding];
                if (!utf8 || utf8.length > 131072 - total) return 0;
                total += utf8.length;
                char name[16];
                int count = snprintf(name, sizeof(name), "Page %lu", (unsigned long)index + 1);
                if (count < 1 || (size_t)count >= sizeof(name)) return 0;
                if (index != 0) fputc(';', output);
                print_encoded(output, (const unsigned char *)name, (size_t)count);
                fputc(',', output);
                if (utf8.length) print_encoded(output, utf8.bytes, utf8.length);
                if (ferror(output)) return 0;
            }
        }
        return fflush(output) == 0;
    }
}

CGImageRef draw_pdf_page(CGPDFPageRef page, size_t max_edge) {
    CGRect box = CGPDFPageGetBoxRect(page, kCGPDFCropBox);
    if (!isfinite(box.origin.x) || !isfinite(box.origin.y) || !isfinite(box.size.width) ||
        !isfinite(box.size.height) || fabs(box.origin.x) > 1e7 || fabs(box.origin.y) > 1e7 ||
        box.size.width < 0.01 || box.size.height < 0.01 || box.size.width > 1e7 || box.size.height > 1e7) return NULL;
    int rotation = CGPDFPageGetRotationAngle(page);
    int sideways = rotation % 180 != 0;
    CGFloat width = sideways ? box.size.height : box.size.width;
    CGFloat height = sideways ? box.size.width : box.size.height;
    CGFloat scale = max_edge / fmax(width, height);
    size_t pixels_wide = (size_t)fmax(1, round(width * scale));
    size_t pixels_high = (size_t)fmax(1, round(height * scale));
    CGColorSpaceRef colors = CGColorSpaceCreateDeviceRGB();
    if (!colors) return NULL;
    CGContextRef bitmap = CGBitmapContextCreate(NULL, pixels_wide, pixels_high, 8, 0, colors,
                                                  (CGBitmapInfo)kCGImageAlphaNoneSkipLast);
    CGColorSpaceRelease(colors);
    if (!bitmap) return NULL;
    CGRect output = CGRectMake(0, 0, pixels_wide, pixels_high);
    CGContextSetRGBFillColor(bitmap, 1, 1, 1, 1);
    CGContextFillRect(bitmap, output);
    CGRect fitting_box = CGRectMake(0, 0, pixels_wide / scale, pixels_high / scale);
    CGContextScaleCTM(bitmap, scale, scale);
    CGContextConcatCTM(bitmap, CGPDFPageGetDrawingTransform(page, kCGPDFCropBox, fitting_box, 0, true));
    CGContextClipToRect(bitmap, box);
    CGContextDrawPDFPage(bitmap, page);
    CGImageRef image = CGBitmapContextCreateImage(bitmap);
    CGContextRelease(bitmap);
    return image;
}

static int write_png(CGImageRef image, size_t pages, size_t duration_ms, FILE *output) {
    CFMutableDataRef png = CFDataCreateMutable(NULL, 0);
    if (!png) return 0;
    CGImageDestinationRef encoder = CGImageDestinationCreateWithData(png, CFSTR("public.png"), 1, NULL);
    int ok = 0;
    if (encoder) {
        CGImageDestinationAddImage(encoder, image, NULL);
        if (CGImageDestinationFinalize(encoder)) {
            if (CFDataGetLength(png) > RASTER_PNG_LIMIT) {
                ok = -1;
            } else {
                if (pages != 0) fprintf(output, "%zu,", pages);
                if (duration_ms != 0) fprintf(output, "%zu,", duration_ms);
                print_encoded(output, CFDataGetBytePtr(png), (size_t)CFDataGetLength(png));
                ok = fflush(output) == 0 && !ferror(output);
            }
        }
        CFRelease(encoder);
    }
    CFRelease(png);
    return ok;
}

static CGImageRef draw_image_thumbnail(CGImageSourceRef source, size_t index, size_t edge) {
    NSDictionary *options = @{
        (__bridge NSString *)kCGImageSourceCreateThumbnailFromImageAlways: @YES,
        (__bridge NSString *)kCGImageSourceCreateThumbnailWithTransform: @YES,
        (__bridge NSString *)kCGImageSourceThumbnailMaxPixelSize: @(edge)
    };
    CGImageRef decoded = CGImageSourceCreateThumbnailAtIndex(source, index, (__bridge CFDictionaryRef)options);
    if (!decoded) return NULL;
    size_t width = CGImageGetWidth(decoded), height = CGImageGetHeight(decoded);
    CGColorSpaceRef colors = CGColorSpaceCreateWithName(kCGColorSpaceSRGB);
    CGContextRef bitmap = NULL;
    if (colors && width > 0 && height > 0 && width <= edge && height <= edge) {
        bitmap = CGBitmapContextCreate(NULL, width, height, 8, 0, colors,
                                       (CGBitmapInfo)kCGImageAlphaPremultipliedLast);
    }
    if (colors) CGColorSpaceRelease(colors);
    if (bitmap) CGContextDrawImage(bitmap, CGRectMake(0, 0, width, height), decoded);
    CGImageRelease(decoded);
    if (!bitmap) return NULL;
    // Encode newly drawn pixels without copying source metadata.
    CGImageRef preview = CGBitmapContextCreateImage(bitmap);
    CGContextRelease(bitmap);
    return preview;
}

static int image_dimensions_allowed(size_t width, size_t height) {
    return width > 0 && width <= 8192 && height > 0 && height <= 8192 && width * height <= 16000000;
}

static NSDictionary *image_preview_properties(CGImageSourceRef source, NSString *expected, size_t index, size_t pages) {
    if (![expected isEqualToString:(__bridge NSString *)CGImageSourceGetType(source)] ||
        CGImageSourceGetStatus(source) != kCGImageStatusComplete ||
        pages > IMAGE_PAGE_LIMIT || index >= pages ||
        CGImageSourceGetStatusAtIndex(source, index) != kCGImageStatusComplete) return nil;
    NSDictionary *properties = CFBridgingRelease(CGImageSourceCopyPropertiesAtIndex(source, index, NULL));
    size_t width = [properties[(__bridge NSString *)kCGImagePropertyPixelWidth] unsignedLongLongValue];
    size_t height = [properties[(__bridge NSString *)kCGImagePropertyPixelHeight] unsignedLongLongValue];
    return image_dimensions_allowed(width, height) ? properties : nil;
}

static size_t gif_frame_duration(NSDictionary *properties) {
    NSDictionary *gif = properties[(__bridge NSString *)kCGImagePropertyGIFDictionary];
    double seconds = [gif[(__bridge NSString *)kCGImagePropertyGIFUnclampedDelayTime] doubleValue];
    if (!isfinite(seconds) || seconds < 0.15) seconds = 0.15;
    return (size_t)lround(fmin(seconds, 10.0) * 1000.0);
}

int raster_image(const unsigned char *data, size_t length, const char *type, size_t page, FILE *output) {
    int gif = strcmp(type, "com.compuserve.gif") == 0;
    if (gif) {
        if (length < 10) return 0;
        // GIF frames can occupy only part of the logical screen.
        size_t width = data[6] | ((size_t)data[7] << 8);
        size_t height = data[8] | ((size_t)data[9] << 8);
        if (!image_dimensions_allowed(width, height)) return 0;
    }
    @autoreleasepool {
        NSData *input = [NSData dataWithBytesNoCopy:(void *)data length:length freeWhenDone:NO];
        NSDictionary *options = @{(__bridge NSString *)kCGImageSourceShouldCache: @NO};
        CGImageSourceRef source = CGImageSourceCreateWithData((__bridge CFDataRef)input,
                                                              (__bridge CFDictionaryRef)options);
        if (!source) return 0;
        int ok = 0;
        size_t pages = CGImageSourceGetCount(source);
        size_t index = page > 0 ? page - 1 : 0;
        NSDictionary *properties = image_preview_properties(source, [NSString stringWithUTF8String:type], index, pages);
        if (properties) {
            size_t duration_ms = gif && page > 0 ? gif_frame_duration(properties) : 0;
            const size_t edges[] = {RASTER_EDGE, RASTER_FALLBACK_EDGE};
            for (size_t attempt = 0; attempt < sizeof(edges) / sizeof(edges[0]); ++attempt) {
                CGImageRef preview = draw_image_thumbnail(source, index, edges[attempt]);
                if (!preview) break;
                ok = write_png(preview, page > 0 ? pages : 0, duration_ms, output);
                CGImageRelease(preview);
                if (ok >= 0) break;
            }
        }
        CFRelease(source);
        return ok == 1;
    }
}

int raster_pdf_page(const unsigned char *data, size_t length, size_t number, FILE *output) {
    CGDataProviderRef provider = CGDataProviderCreateWithData(NULL, data, length, NULL);
    if (!provider) return 0;
    CGPDFDocumentRef document = CGPDFDocumentCreateWithProvider(provider);
    CGDataProviderRelease(provider);
    if (!document) return 0;
    size_t pages = CGPDFDocumentGetNumberOfPages(document);
    int ok = 0;
    if (!CGPDFDocumentIsEncrypted(document) && number >= 1 && number <= pages && pages <= PDF_PAGE_LIMIT) {
        CGPDFPageRef page = CGPDFDocumentGetPage(document, number);
        if (page) {
            const size_t edges[] = {RASTER_EDGE, RASTER_FALLBACK_EDGE};
            for (size_t index = 0; index < sizeof(edges) / sizeof(edges[0]); ++index) {
                CGImageRef image = draw_pdf_page(page, edges[index]);
                if (!image) break;
                ok = write_png(image, pages, 0, output);
                CGImageRelease(image);
                if (ok >= 0) break;
            }
        }
    }
    CGPDFDocumentRelease(document);
    return ok == 1;
}

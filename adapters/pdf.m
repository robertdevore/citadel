#import <PDFKit/PDFKit.h>
#import <ImageIO/ImageIO.h>

#include <dlfcn.h>
#include <math.h>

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

static CGImageRef draw_pdf_page(CGPDFPageRef page, size_t max_edge) {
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

static int write_png(CGImageRef image, size_t pages, FILE *output) {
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
                fprintf(output, "%zu,", pages);
                print_encoded(output, CFDataGetBytePtr(png), (size_t)CFDataGetLength(png));
                ok = fflush(output) == 0 && !ferror(output);
            }
        }
        CFRelease(encoder);
    }
    CFRelease(png);
    return ok;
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
                ok = write_png(image, pages, output);
                CGImageRelease(image);
                if (ok >= 0) break;
            }
        }
    }
    CGPDFDocumentRelease(document);
    return ok == 1;
}

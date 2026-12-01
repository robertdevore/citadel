#import <PDFKit/PDFKit.h>

#include <dlfcn.h>

#include "crypto.h"
#include "pdf.h"

static Class pdf_document;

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
        if (pages == 0 || pages > 64) return 0;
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

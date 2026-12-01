#import <CoreGraphics/CoreGraphics.h>
#import <CoreText/CoreText.h>
#import <Foundation/Foundation.h>

#include "crypto.h"
#include "pdf.h"

#include <sodium.h>
#include <string.h>

enum { REPORT_TEXT_LIMIT = 65536, REPORT_PDF_LIMIT = 262144, REPORT_PAGE_LIMIT = 24 };

static size_t append_pdf_bytes(void *output, const void *bytes, size_t length) {
    NSMutableData *pdf = (__bridge NSMutableData *)output;
    if (length > REPORT_PDF_LIMIT - pdf.length) return 0;
    [pdf appendBytes:bytes length:length];
    return length;
}

static BOOL replace_unique(NSMutableData *data, NSString *pattern, NSData *replacement) {
    NSString *text = [[NSString alloc] initWithData:data encoding:NSISOLatin1StringEncoding];
    if (!text || text.length != data.length) return NO;
    NSRegularExpression *regex = [NSRegularExpression regularExpressionWithPattern:pattern options:0 error:nil];
    NSArray<NSTextCheckingResult *> *matches = [regex matchesInString:text options:0 range:NSMakeRange(0, text.length)];
    if (matches.count != 1) return NO;
    NSTextCheckingResult *match = matches.firstObject;
    for (NSUInteger index = 1; index < match.numberOfRanges; ++index) {
        NSRange range = [match rangeAtIndex:index];
        if (range.length != replacement.length) return NO;
        [data replaceBytesInRange:range withBytes:replacement.bytes];
    }
    return YES;
}

static BOOL normalize_metadata(NSMutableData *pdf, const char *input, size_t length) {
    unsigned char identifier[16];
    char hex[sizeof identifier * 2 + 1];
    if (crypto_generichash(identifier, sizeof identifier, (const unsigned char *)input, length, NULL, 0)) return NO;
    sodium_bin2hex(hex, sizeof hex, identifier, sizeof identifier);
    NSData *id_bytes = [NSData dataWithBytes:hex length:sizeof hex - 1];
    // Quartz writes variable-width data elsewhere. Replace only these fixed-length values so xref offsets stay valid.
    NSData *date = [@"20000101000000" dataUsingEncoding:NSASCIIStringEncoding];
    return replace_unique(pdf, @"/CreationDate \\(D:([0-9]{14})Z00'00'\\)", date) &&
        replace_unique(pdf, @"/ModDate \\(D:([0-9]{14})Z00'00'\\)", date) &&
        replace_unique(pdf, @"/ID \\[ <([0-9a-f]{32})>\\s+<([0-9a-f]{32})> \\] >>\\s+startxref\\s+[0-9]+\\s+%%EOF\\s*\\z", id_bytes);
}

static NSMutableData *draw_report(NSString *text) {
    CTFontRef font = CTFontCreateWithName(CFSTR("Helvetica"), 11, NULL);
    CTFontRef heading = CTFontCreateWithName(CFSTR("Helvetica-Bold"), 13, NULL);
    if (!font || !heading) {
        if (font) CFRelease(font);
        if (heading) CFRelease(heading);
        return nil;
    }
    NSString *font_key = (__bridge NSString *)kCTFontAttributeName;
    NSMutableAttributedString *source = [[NSMutableAttributedString alloc]
        initWithString:text attributes:@{font_key: (__bridge id)font}];
    NSRegularExpression *headers = [NSRegularExpression regularExpressionWithPattern:@"(?m)^#{1,2} [^\\n]+" options:0 error:nil];
    NSArray<NSTextCheckingResult *> *marks = [headers matchesInString:text options:0 range:NSMakeRange(0, text.length)];
    for (NSTextCheckingResult *match in marks.reverseObjectEnumerator) {
        [source addAttribute:font_key value:(__bridge id)heading range:match.range];
        NSUInteger prefix = [text characterAtIndex:match.range.location + 1] == '#' ? 3 : 2;
        [source deleteCharactersInRange:NSMakeRange(match.range.location, prefix)];
    }
    CFRelease(font);
    CFRelease(heading);
    CTFramesetterRef setter = CTFramesetterCreateWithAttributedString((__bridge CFAttributedStringRef)source);
    CGRect size = CGRectMake(0, 0, 612, 792);
    CGPathRef body = CGPathCreateWithRect(CGRectInset(size, 48, 48), NULL);
    NSMutableData *pdf = [NSMutableData data];
    CGDataConsumerCallbacks callbacks = {append_pdf_bytes, NULL};
    CGDataConsumerRef consumer = CGDataConsumerCreate((__bridge void *)pdf, &callbacks);
    CGContextRef context = consumer ? CGPDFContextCreate(consumer, &size, NULL) : NULL;
    CFIndex position = 0;
    if (context && setter && body) {
        for (size_t pages = 0; position < (CFIndex)source.length && pages < REPORT_PAGE_LIMIT; ++pages) {
            CTFrameRef frame = CTFramesetterCreateFrame(setter, CFRangeMake(position, 0), body, NULL);
            if (!frame) break;
            CFRange shown = CTFrameGetVisibleStringRange(frame);
            if (shown.location != position || shown.length <= 0) {
                CFRelease(frame);
                break;
            }
            CGPDFContextBeginPage(context, NULL);
            CGContextSetTextMatrix(context, CGAffineTransformIdentity);
            CTFrameDraw(frame, context);
            CGPDFContextEndPage(context);
            position += shown.length;
            CFRelease(frame);
        }
    }
    if (context) {
        CGPDFContextClose(context);
        CGContextRelease(context);
    }
    if (consumer) CGDataConsumerRelease(consumer);
    if (setter) CFRelease(setter);
    if (body) CGPathRelease(body);
    return position == (CFIndex)source.length && pdf.length ? pdf : nil;
}

int render_report_pdf(const char *encoded, FILE *output) {
    @autoreleasepool {
        size_t length = 0;
        char *input = decode_field(encoded, REPORT_TEXT_LIMIT, &length);
        if (!input) return 0;
        NSString *text = [[NSString alloc] initWithBytes:input length:length encoding:NSUTF8StringEncoding];
        NSMutableData *pdf = text.length ? draw_report(text) : nil;
        BOOL valid = pdf && normalize_metadata(pdf, input, length);
        sodium_memzero(input, length);
        free(input);
        if (!valid) return 0;
        unsigned char digest[crypto_hash_sha256_BYTES];
        char hex[sizeof digest * 2 + 1];
        crypto_hash_sha256(digest, pdf.bytes, pdf.length);
        fprintf(output, "OK %s:", sodium_bin2hex(hex, sizeof hex, digest, sizeof digest));
        return print_encoded(output, pdf.bytes, pdf.length) && fputc('\n', output) != EOF && !ferror(output);
    }
}

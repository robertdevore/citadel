#include "office.h"
#include "job.h"
#include "pdf.h"
#include "crypto.h"
#include "mail.h"
#include "media.h"
#include "web-page.h"
#include "structured.h"

#include <archive.h>
#include <archive_entry.h>
#include <locale.h>
#include <signal.h>
#include <sodium.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <limits.h>

#define ARCHIVE_LIMIT (16U * 1024U * 1024U)
#define MEMBER_LIMIT (128U * 1024U)
#define ZIP_MEMBER_LIMIT (256U * 1024U)
#define EXPANDED_LIMIT (288U * 1024U)
#define REPLY_LIMIT (416U * 1024U)
#define ENTRY_COUNT 512
#define ZIP_ENTRY_COUNT 128
#define ZIP_FILE_COUNT 16
#define ZIP_DIRECTORY_DEPTH 8
#define NAME_LIMIT 240

static int equal(const char *left, const char *right) { return strcmp(left, right) == 0; }

static int valid_name(const char *name) {
    if (name == NULL || *name == '\0' || *name == '/' || strlen(name) > NAME_LIMIT) return 0;
    const char *part = name;
    for (const char *p = name;; ++p) {
        if (*p == '/' || *p == '\0') {
            size_t length = (size_t)(p - part);
            if (length == 0) return *p == '\0' && p > name && p[-1] == '/';
            if ((length == 1 && part[0] == '.') ||
                (length == 2 && part[0] == '.' && part[1] == '.')) return 0;
            if (*p == '\0') return 1;
            part = p + 1;
        } else if ((unsigned char)*p < 32 || *p == 127 || *p == '\\' || *p == ':') {
            return 0;
        }
    }
}

static int numbered_member(const char *name, const char *prefix) {
    size_t length = strlen(prefix);
    if (strncmp(name, prefix, length) != 0) return 0;
    const char *number = name + length;
    if (*number < '1' || *number > '9') return 0;
    const char *end = number;
    while (*end >= '0' && *end <= '9') ++end;
    return end - number <= 5 && equal(end, ".xml");
}

static int selected(const char *format, const char *name) {
    if (equal(name, "[Content_Types].xml")) return 1;
    if (equal(format, "docx")) return equal(name, "word/document.xml");
    if (equal(format, "xlsx")) {
        return equal(name, "xl/workbook.xml") || equal(name, "xl/_rels/workbook.xml.rels") ||
            equal(name, "xl/sharedStrings.xml") ||
            numbered_member(name, "xl/worksheets/sheet");
    }
    return equal(name, "ppt/presentation.xml") || equal(name, "ppt/_rels/presentation.xml.rels") ||
        numbered_member(name, "ppt/slides/slide");
}

static int read_member(struct archive *zip, struct archive_entry *entry,
                       unsigned char *buffer, size_t available, size_t *size) {
    la_int64_t declared = archive_entry_size(entry);
    if (!archive_entry_size_is_set(entry) || declared < 0 ||
        (unsigned long long)declared > available) return 0;
    size_t total = 0;
    while (total < (size_t)declared) {
        la_ssize_t bytes = archive_read_data(zip, buffer + total, (size_t)declared - total);
        if (bytes <= 0) return 0;
        total += (size_t)bytes;
    }
    unsigned char extra;
    if (archive_read_data(zip, &extra, 1) != 0) return 0;
    *size = total;
    return 1;
}

static int valid_zip_entry(const char *name, struct archive_entry *entry, mode_t type) {
    const char *end = name + strlen(name);
    int directory = type == AE_IFDIR;
    if (directory != (end[-1] == '/') || (directory && archive_entry_size(entry) != 0)) return 0;
    size_t depth = 0;
    for (const char *p = name; p < end; ++p) {
        if (*p == '/') ++depth;
    }
    return depth <= ZIP_DIRECTORY_DEPTH;
}

static int conflicts(const char *left, const char *right) {
    size_t a = strlen(left), b = strlen(right);
    if (a == b) return equal(left, right);
    if (a > b) return conflicts(right, left);
    // A regular file cannot occupy a directory used by another member.
    return left[a - 1] != '/' && right[a] == '/' && memcmp(left, right, a) == 0;
}

static int collect(const char *format, const unsigned char *data, size_t length, FILE *output) {
    struct archive *zip = archive_read_new();
    if (zip == NULL) return 0;
    int archive_import = equal(format, "zip");
    size_t member_limit = archive_import ? ZIP_MEMBER_LIMIT : MEMBER_LIMIT;
    size_t entry_limit = archive_import ? ZIP_ENTRY_COUNT : ENTRY_COUNT;
    size_t file_limit = archive_import ? ZIP_FILE_COUNT : 64;
    unsigned char *part = malloc(member_limit);
    char (*names)[NAME_LIMIT + 1] = calloc(entry_limit, NAME_LIMIT + 1);
    int ok = part != NULL && names != NULL &&
        archive_read_support_format_zip_seekable(zip) == ARCHIVE_OK &&
        archive_read_open_memory(zip, data, length) == ARCHIVE_OK;
    size_t count = 0, expanded = 0, emitted = 0;
    struct archive_entry *entry;
    while (ok) {
        int status = archive_read_next_header(zip, &entry);
        if (status == ARCHIVE_EOF) break;
        if (status != ARCHIVE_OK || count == entry_limit) { ok = 0; break; }
        const char *name = archive_import ? archive_entry_pathname_utf8(entry) : archive_entry_pathname(entry);
        mode_t type = archive_entry_filetype(entry);
        if (!valid_name(name) || (type != AE_IFREG && type != AE_IFDIR) ||
            archive_entry_hardlink(entry) != NULL || archive_entry_symlink(entry) != NULL ||
            archive_entry_is_encrypted(entry)) { ok = 0; break; }
        if (archive_import && !valid_zip_entry(name, entry, type)) { ok = 0; break; }
        for (size_t i = 0; i < count; ++i) {
            if (archive_import ? conflicts(names[i], name) : equal(names[i], name)) { ok = 0; break; }
        }
        if (!ok) break;
        strcpy(names[count++], name);
        if (archive_import ? type == AE_IFDIR : !selected(format, name)) continue;
        size_t size = 0;
        size_t remaining = EXPANDED_LIMIT - expanded;
        if (type != AE_IFREG || emitted == file_limit ||
            !read_member(zip, entry, part, remaining < member_limit ? remaining : member_limit, &size) ||
            (!archive_import && size == 0)) { ok = 0; break; }
        expanded += size;
        if ((emitted++ > 0 && fputc(';', output) == EOF) ||
            !print_encoded(output, (const unsigned char *)name, strlen(name)) ||
            fputc(',', output) == EOF || !print_encoded(output, part, size)) { ok = 0; break; }
    }
    free(names);
    if (part != NULL) {
        sodium_memzero(part, member_limit);
        free(part);
    }
    archive_read_free(zip);
    return ok && emitted > 0 && fflush(output) == 0;
}

static int is_ocr(const char *format) {
    return equal(format, "ocr-pdf") || equal(format, "ocr-png") || equal(format, "ocr-jpg");
}

static size_t raster_number(const char *format) {
    if (strncmp(format, "pdf-raster-", 11) != 0) return 0;
    const char *number = format + 11;
    size_t digits = strlen(number);
    if (digits == 0 || digits > 2 || strspn(number, "0123456789") != digits) return 0;
    size_t page = (size_t)atoi(number);
    return page <= PDF_PAGE_LIMIT ? page : 0;
}

static const char *image_type(const char *format, size_t *page) {
    *page = 0;
    if (equal(format, "image-png")) return "public.png";
    if (equal(format, "image-jpeg")) return "public.jpeg";
    if (equal(format, "image-gif")) return "com.compuserve.gif";
    if (equal(format, "image-tiff")) return "public.tiff";
    const char *type;
    const char *number;
    if (strncmp(format, "image-tiff-", 11) == 0) {
        type = "public.tiff";
        number = format + 11;
    } else if (strncmp(format, "image-gif-", 10) == 0) {
        type = "com.compuserve.gif";
        number = format + 10;
    } else return NULL;
    size_t digits = strlen(number);
    if (digits == 0 || digits > 3 || number[0] == '0' || strspn(number, "0123456789") != digits) return NULL;
    *page = (size_t)atoi(number);
    return *page <= IMAGE_PAGE_LIMIT ? type : NULL;
}

static int supported(const char *format) {
    size_t frame;
    return equal(format, "pdf") || equal(format, "docx") || equal(format, "xlsx") || equal(format, "pptx") ||
        equal(format, "zip") || equal(format, "eml") || equal(format, "mbox") ||
        equal(format, "html") || equal(format, "mhtml") ||
        structured_format(format) || media_format(format) || raster_number(format) != 0 ||
        image_type(format, &frame) != NULL || wave_preview_start(format, &frame) || movie_preview_offset(format, &frame) ||
        is_ocr(format) || pdf_mask_format(format);
}

static size_t document_limit(const char *format) {
    size_t offset;
    if (movie_preview_offset(format, &offset)) return MOVIE_PREVIEW_LIMIT;
    if (media_format(format)) return MEDIA_SAMPLE_LIMIT;
    if (equal(format, "eml")) return MAIL_LIMIT;
    if (equal(format, "mbox")) return MBOX_LIMIT;
    if (equal(format, "html")) return HTML_LIMIT;
    if (equal(format, "mhtml")) return MHTML_LIMIT;
    if (structured_format(format)) return STRUCTURED_LIMIT;
    return ARCHIVE_LIMIT;
}

static int matches_format(const char *format, const unsigned char *data, size_t length) {
    size_t frame;
    if (structured_format(format)) return 1;
    if (media_format(format)) return length > 8;
    if (equal(format, "eml") || equal(format, "mbox") || equal(format, "html") || equal(format, "mhtml")) return length > 0;
    if (equal(format, "pdf") || equal(format, "ocr-pdf") || raster_number(format) != 0 || pdf_mask_format(format))
        return length >= 5 && memcmp(data, "%PDF-", 5) == 0;
    if (equal(format, "ocr-png") || equal(format, "image-png"))
        return length >= 8 && memcmp(data, "\x89PNG\r\n\x1a\n", 8) == 0;
    if (equal(format, "ocr-jpg") || equal(format, "image-jpeg"))
        return length >= 3 && memcmp(data, "\xff\xd8\xff", 3) == 0;
    const char *image = image_type(format, &frame);
    if (image && equal(image, "com.compuserve.gif"))
        return length >= 6 && (memcmp(data, "GIF87a", 6) == 0 || memcmp(data, "GIF89a", 6) == 0);
    if (image && equal(image, "public.tiff"))
        return length >= 8 && (memcmp(data, "II\x2a\0", 4) == 0 || memcmp(data, "MM\0\x2a", 4) == 0);
    if (wave_preview_start(format, &frame))
        return length >= 12 && memcmp(data, "RIFF", 4) == 0 && memcmp(data + 8, "WAVE", 4) == 0;
    if (movie_preview_offset(format, &frame)) return length >= 16;
    return length >= 4 && memcmp(data, "PK\003\004", 4) == 0;
}

int document_worker_main(const char *format) {
    if (!supported(format) || is_ocr(format)) return 2;
    signal(SIGALRM, SIG_DFL);
    alarm(7);
    int text_pdf = equal(format, "pdf");
    size_t page = raster_number(format);
    int redact = pdf_mask_format(format);
    size_t image_page;
    const char *image = image_type(format, &image_page);
    size_t start_frame = 0;
    int audio = wave_preview_start(format, &start_frame);
    size_t movie_offset = 0;
    int movie = movie_preview_offset(format, &movie_offset);
    // Load only trusted process dependencies before isolation. Input is read after sandboxing.
    if (text_pdf && !load_pdf_processor()) return 2;
    if (equal(format, "zip") && setlocale(LC_CTYPE, "en_US.UTF-8") == NULL) return 2;
    if (!sandbox_document_worker(text_pdf || page != 0 || redact || image != NULL)) return 2;
    size_t limit = document_limit(format);
    unsigned char *archive = malloc(limit + 1);
    if (archive == NULL) return 2;
    size_t size = fread(archive, 1, limit + 1, stdin);
    int ok = 0;
    if (!ferror(stdin) && size <= limit && matches_format(format, archive, size)) {
        if (page != 0) ok = raster_pdf_page(archive, size, page, stdout);
        else if (image != NULL) ok = raster_image(archive, size, image, image_page, stdout);
        else if (audio) ok = render_wave_preview(archive, size, start_frame, stdout);
        else if (movie) ok = render_movie_preview(archive, size, movie_offset, stdout);
        else if (redact) ok = redact_pdf(archive, size, format, stdout);
        else if (text_pdf) ok = collect_pdf_pages(archive, size, stdout);
        else if (equal(format, "eml") || equal(format, "mbox")) ok = collect_mail(format, archive, size, stdout);
        else if (equal(format, "html")) ok = collect_html(archive, size, NULL, stdout);
        else if (equal(format, "mhtml")) ok = collect_mhtml(archive, size, stdout);
        else if (structured_format(format)) ok = collect_structured(format, archive, size, stdout);
        else if (media_format(format)) ok = collect_media(format, archive, size, stdout);
        else ok = collect(format, archive, size, stdout);
    }
    sodium_memzero(archive, size);
    free(archive);
    return ok ? 0 : 1;
}

static int ocr_worker_path(const char *program, char worker[PATH_MAX]) {
    if (program[0] != '/') return 0;
    const char *slash = strrchr(program, '/');
    if (slash - program >= PATH_MAX) return 0;
    int size = snprintf(worker, PATH_MAX, "%.*s/citadel-ocr-worker", (int)(slash - program), program);
    return size >= 0 && size < PATH_MAX;
}

int document_ocr_available(const char *program) {
    char worker[PATH_MAX];
    return ocr_worker_path(program, worker) && access(worker, X_OK) == 0;
}

static int collect_isolated(const char *program, const char *format,
                           const unsigned char *data, size_t length, char *output, size_t *used) {
    char worker[PATH_MAX];
    char *const argv[] = {(char *)program, "--document-worker", (char *)format, NULL};
    char *const ocr_argv[] = {worker, (char *)format, NULL};
    char *const environment[] = {NULL};
    char *const ocr_environment[] = {"OMP_THREAD_LIMIT=1", NULL};
    struct job_spec job = {program, argv, environment, 9000, 256U * 1024U * 1024U, NULL, NULL};
    if (is_ocr(format)) {
        if (!ocr_worker_path(program, worker)) return 0;
        job.program = worker;
        job.argv = ocr_argv;
        job.environment = ocr_environment;
    }
    if (run_job(&job, data, length, (unsigned char *)output, REPLY_LIMIT, used) != JOB_OK) return 0;
    const char *alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/=,;";
    for (size_t i = 0; i < *used; ++i) {
        if (output[i] == '\0' || strchr(alphabet, output[i]) == NULL) return 0;
    }
    return 1;
}

int document_parts(const char *program, const char *format, const char *key, const char *context,
                 const char *source, size_t expected, FILE *reply) {
    if (!supported(format)) return 0;
    int sampled = media_format(format);
    if (sampled && (expected == 0 || expected > MAX_OBJECT)) return 0;
    size_t limit = document_limit(format);
    unsigned char *archive = malloc(limit);
    char *parts = malloc(REPLY_LIMIT);
    char digest[65];
    size_t size = 0, input = 0, written = 0;
    int ok = archive != NULL && parts != NULL;
    if (ok && sampled) {
        size = expected;
        input = size < 2 * MEDIA_EDGE ? size + 8 : limit;
        media_sample_header(archive, size);
        ok = read_authenticated_edges(key, context, source, archive + 8, size, MEDIA_EDGE, digest);
    } else if (ok) {
        ok = read_authenticated_bytes(key, context, source, archive, limit, &size, digest);
        input = size;
        if (expected != 0 && size != expected) ok = 0;
    }
    if (ok) ok = matches_format(format, archive, input) && collect_isolated(program, format, archive, input, parts, &written);
    if (ok) {
        fprintf(reply, "OK %zu:%s:", size, digest);
        fwrite(parts, 1, written, reply);
        fputc('\n', reply);
    }
    if (archive != NULL) {
        sodium_memzero(archive, input);
        free(archive);
    }
    if (parts != NULL) {
        sodium_memzero(parts, written);
        free(parts);
    }
    return ok;
}

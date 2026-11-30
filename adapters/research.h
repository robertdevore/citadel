#ifndef CITADEL_RESEARCH_H
#define CITADEL_RESEARCH_H

#define RESEARCH_URL_LIMIT 1024
#define RESEARCH_CONTENT_LIMIT 262144
#define RESEARCH_REPLY_LIMIT (2 * RESEARCH_CONTENT_LIMIT)

int research_validate_url(const char *url);
int research_worker(void);

#endif

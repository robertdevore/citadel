#import <AppKit/AppKit.h>
#import <WebKit/WebKit.h>

@interface EmbeddedFixture : NSObject <WKNavigationDelegate>
@property (strong) WKWebView *view;
@property (copy) NSString *script;
@property (copy) NSDictionary *fixture;
@end

static void failed(NSString *message) {
    fprintf(stderr, "%s\n", message.UTF8String);
    exit(1);
}

@implementation EmbeddedFixture
- (void)webView:(WKWebView *)view didFinishNavigation:(WKNavigation *)navigation {
    (void)navigation;
    [view callAsyncJavaScript:self.script arguments:@{@"fixture": self.fixture} inFrame:nil
               inContentWorld:WKContentWorld.pageWorld completionHandler:^(id result, NSError *error) {
        if (error) failed(error.userInfo[@"WKJavaScriptExceptionMessage"] ?: error.localizedDescription);
        NSData *json = [NSJSONSerialization dataWithJSONObject:result options:0 error:NULL];
        if (!json) failed(@"Embedded fixture returned invalid results.");
        fwrite(json.bytes, 1, json.length, stdout);
        fputc('\n', stdout);
        exit(0);
    }];
}

- (void)webView:(WKWebView *)view didFailProvisionalNavigation:(WKNavigation *)navigation withError:(NSError *)error {
    (void)view; (void)navigation; (void)error;
    failed(@"Embedded fixture could not load the loopback workstation.");
}
@end

int main(int argc, const char **argv) {
    @autoreleasepool {
        if (argc != 2) failed(@"Supply the checked-in fixture script.");
        NSData *input = [NSFileHandle.fileHandleWithStandardInput readDataToEndOfFile];
        NSDictionary *fixture = [NSJSONSerialization JSONObjectWithData:input options:0 error:NULL];
        if (![fixture isKindOfClass:NSDictionary.class] || ![fixture[@"url"] isKindOfClass:NSString.class])
            failed(@"Invalid embedded fixture arguments.");
        NSURL *url = [NSURL URLWithString:fixture[@"url"]];
        if (![url.host isEqualToString:@"127.0.0.1"] || ![url.scheme isEqualToString:@"http"] || !url.port)
            failed(@"The embedded fixture requires its loopback listener.");
        __attribute__((objc_precise_lifetime)) EmbeddedFixture *driver = [EmbeddedFixture new];
        driver.fixture = fixture;
        driver.script = [NSString stringWithContentsOfFile:@(argv[1]) encoding:NSUTF8StringEncoding error:NULL];
        if (!driver.script) failed(@"The embedded fixture script could not be read.");
        [NSApplication.sharedApplication setActivationPolicy:NSApplicationActivationPolicyProhibited];
        WKWebViewConfiguration *config = [WKWebViewConfiguration new];
        config.websiteDataStore = WKWebsiteDataStore.nonPersistentDataStore;
        config.applicationNameForUserAgent = @"CitadelDesktop";
        driver.view = [[WKWebView alloc] initWithFrame:NSMakeRect(0, 0, 1100, 740) configuration:config];
        driver.view.navigationDelegate = driver;
        driver.view.allowsLinkPreview = NO;
        [driver.view loadRequest:[NSURLRequest requestWithURL:url cachePolicy:NSURLRequestReloadIgnoringLocalCacheData
                                               timeoutInterval:20]];
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 60 * NSEC_PER_SEC), dispatch_get_main_queue(), ^{
            failed(@"Embedded fixture timed out.");
        });
        [NSApp run];
    }
    return 1;
}

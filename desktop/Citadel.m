#import <AppKit/AppKit.h>
#import <Security/Security.h>
#import <WebKit/WebKit.h>
#include <arpa/inet.h>
#include <errno.h>
#include <signal.h>
#include <unistd.h>

static NSString *const ScreenLockedNotification = @"com.apple.screenIsLocked";
static NSString *const LockOnSleep = @"LockOnSleep";
static NSString *const LockOnSessionLock = @"LockOnSessionLock";

// Cold WebKit launches can take longer than the first loopback request.
static const int WorkstationLoadSeconds = 20;

static NSInteger choosePort(void) {
    int socketFD = socket(AF_INET, SOCK_STREAM, 0);
    if (socketFD < 0) return 0;
    struct sockaddr_in address = {.sin_len = sizeof(address), .sin_family = AF_INET,
                                   .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
    socklen_t length = sizeof(address);
    int port = 0;
    if (bind(socketFD, (struct sockaddr *)&address, sizeof(address)) == 0 &&
        getsockname(socketFD, (struct sockaddr *)&address, &length) == 0)
        port = ntohs(address.sin_port);
    close(socketFD);
    return port;
}

static NSString *makeProof(void) {
    unsigned char random[32];
    if (SecRandomCopyBytes(kSecRandomDefault, sizeof(random), random) != errSecSuccess) return nil;
    NSMutableString *proof = [NSMutableString stringWithCapacity:64];
    for (size_t i = 0; i < sizeof(random); i++) [proof appendFormat:@"%02x", random[i]];
    return proof;
}

static NSData *readStartupLine(NSFileHandle *output) {
    char buffer[4096];
    size_t received = 0;
    while (received < sizeof(buffer)) {
        ssize_t count = read(output.fileDescriptor, buffer + received, sizeof(buffer) - received);
        if (count < 0 && errno == EINTR) continue;
        if (count <= 0) return nil;
        char *lineEnd = memchr(buffer + received, '\n', (size_t)count);
        if (lineEnd) return [NSData dataWithBytes:buffer length:(NSUInteger)(lineEnd - buffer)];
        received += (size_t)count;
    }
    return nil;
}

@interface CitadelDesktop : NSObject <NSApplicationDelegate, NSMenuItemValidation, WKNavigationDelegate, NSURLSessionTaskDelegate>
@property BOOL verifyMode;
@property BOOL verifiedWorkstation;
@property BOOL stopping;
@property BOOL systemProtectionTriggered;
@property BOOL verificationSettingsExercised;
@property (copy) NSString *verificationLockEvent;
@property (copy) NSString *verificationPreferencesDomain;
@property (strong) NSUserDefaults *preferences;
@property (strong) NSMenu *protectionMenu;
@property NSInteger port;
@property (copy) NSString *proof;
@property (strong) NSURL *launchURL;
@property (copy) NSString *accessCode;
@property (strong) NSWindow *window;
@property (strong) WKWebView *webView;
@property (strong) NSTask *listener;
@property (strong) NSURLSession *probe;
@property (strong) dispatch_source_t terminationSignal;
@end

@implementation CitadelDesktop
- (void)addProtectionSettingsToMenu:(NSMenu *)applicationMenu {
    self.protectionMenu = [[NSMenu alloc] initWithTitle:@"Session Protection"];
    NSMenuItem *sleep = [self.protectionMenu addItemWithTitle:@"Lock on Sleep"
        action:@selector(toggleProtectionSetting:) keyEquivalent:@""];
    sleep.target = self;
    sleep.representedObject = LockOnSleep;
    NSMenuItem *session = [self.protectionMenu addItemWithTitle:@"Lock on Screen Lock or Session Switch"
        action:@selector(toggleProtectionSetting:) keyEquivalent:@""];
    session.target = self;
    session.representedObject = LockOnSessionLock;
    NSMenuItem *submenu = [[NSMenuItem alloc] initWithTitle:self.protectionMenu.title action:nil keyEquivalent:@""];
    submenu.submenu = self.protectionMenu;
    [applicationMenu addItem:submenu];
}

- (BOOL)validateMenuItem:(NSMenuItem *)item {
    if (item.action == @selector(toggleProtectionSetting:)) {
        item.state = [self.preferences boolForKey:item.representedObject] ? NSControlStateValueOn : NSControlStateValueOff;
        return self.preferences != nil && !self.stopping;
    }
    return YES;
}

- (void)toggleProtectionSetting:(NSMenuItem *)item {
    if (![self validateMenuItem:item]) return;
    NSString *key = item.representedObject;
    [self.preferences setBool:![self.preferences boolForKey:key] forKey:key];
    [self validateMenuItem:item];
}

- (void)applicationDidFinishLaunching:(NSNotification *)notification {
    (void)notification;
    if (self.verificationLockEvent) {
        self.verificationPreferencesDomain = [@"ai.kujolang.citadel.fixture." stringByAppendingString:NSUUID.UUID.UUIDString];
        self.preferences = [[NSUserDefaults alloc] initWithSuiteName:self.verificationPreferencesDomain];
    } else {
        self.preferences = NSUserDefaults.standardUserDefaults;
    }
    [self.preferences registerDefaults:@{LockOnSleep: @YES, LockOnSessionLock: @YES}];
    NSNotificationCenter *workspace = NSWorkspace.sharedWorkspace.notificationCenter;
    [workspace addObserver:self selector:@selector(systemLockEvent:) name:NSWorkspaceWillSleepNotification object:nil];
    [workspace addObserver:self selector:@selector(systemLockEvent:) name:NSWorkspaceSessionDidResignActiveNotification object:nil];
    [NSDistributedNotificationCenter.defaultCenter addObserver:self selector:@selector(systemLockEvent:)
        name:ScreenLockedNotification object:nil suspensionBehavior:NSNotificationSuspensionBehaviorDeliverImmediately];
    __weak CitadelDesktop *desktop = self;
    self.port = choosePort();
    self.proof = makeProof();
    if (!self.port || !self.proof) { [self fail:@"setup"]; return; }

    NSURL *resources = NSBundle.mainBundle.resourceURL;
    if (!resources) { [self fail:@"resources"]; return; }
    NSURL *workstation = [resources URLByAppendingPathComponent:@"workstation" isDirectory:YES];
    NSString *bin = [resources URLByAppendingPathComponent:@"bin" isDirectory:YES].path;
    NSMutableDictionary *environment = [@{@"HOME": NSHomeDirectory(), @"TMPDIR": NSTemporaryDirectory(),
        @"PATH": [bin stringByAppendingString:@":/usr/bin:/bin"], @"CITADEL_DESKTOP_PROOF": self.proof,
        @"CITADEL_DESKTOP_PARENT": [NSString stringWithFormat:@"%d", getpid()]} mutableCopy];
    NSString *home = NSProcessInfo.processInfo.environment[@"CITADEL_HOME"];
    if (home.length) environment[@"CITADEL_HOME"] = home;
    self.listener = [NSTask new];
    self.listener.executableURL = [workstation URLByAppendingPathComponent:@"citadel"];
    self.listener.currentDirectoryURL = workstation;
    self.listener.environment = environment;
    self.listener.arguments = @[@"--json", @"start", [NSString stringWithFormat:@"%ld", (long)self.port]];
    self.listener.standardInput = NSFileHandle.fileHandleWithNullDevice;
    self.listener.standardError = NSFileHandle.fileHandleWithNullDevice;
    NSPipe *output = [NSPipe pipe];
    self.listener.standardOutput = output;
    self.listener.terminationHandler = ^(NSTask *task) {
        (void)task;
        dispatch_async(dispatch_get_main_queue(), ^{ if (!desktop.stopping) [desktop fail:@"listener-exited"]; });
    };
    if (![self.listener launchAndReturnError:nil]) { [self fail:@"launch"]; return; }
    if (getpgid(self.listener.processIdentifier) != self.listener.processIdentifier) {
        [self fail:@"listener-process-group"];
        return;
    }
    signal(SIGTERM, SIG_IGN);
    self.terminationSignal = dispatch_source_create(DISPATCH_SOURCE_TYPE_SIGNAL, SIGTERM, 0, dispatch_get_main_queue());
    dispatch_source_set_event_handler(self.terminationSignal, ^{ [NSApp terminate:desktop]; });
    dispatch_resume(self.terminationSignal);
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        NSData *line = readStartupLine(output.fileHandleForReading);
        dispatch_async(dispatch_get_main_queue(), ^{ [desktop readStartup:line]; });
    });
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 12 * NSEC_PER_SEC), dispatch_get_main_queue(), ^{
        if (!desktop.webView && !desktop.stopping) [desktop fail:@"startup-timeout"];
    });
}

- (void)systemLockEvent:(NSNotification *)notification {
    if (!NSThread.isMainThread) {
        dispatch_async(dispatch_get_main_queue(), ^{ [self systemLockEvent:notification]; });
        return;
    }
    NSString *key = [notification.name isEqualToString:NSWorkspaceWillSleepNotification]
        ? LockOnSleep : LockOnSessionLock;
    BOOL enabled = [self.preferences boolForKey:key];
    if (!enabled || self.stopping) return;
    self.systemProtectionTriggered = YES;
    [NSApp terminate:self];
}

- (void)readStartup:(NSData *)line {
    if (self.stopping) return;
    if (!line.length) { [self fail:@"startup-record"]; return; }
    id envelope = [NSJSONSerialization JSONObjectWithData:line options:0 error:nil];
    if (![envelope isKindOfClass:NSDictionary.class] || ![envelope[@"ok"] isEqual:@YES]) {
        [self fail:@"startup-envelope"];
        return;
    }
    id result = envelope[@"result"];
    id address = [result isKindOfClass:NSDictionary.class] ? result[@"url"] : nil;
    id code = [result isKindOfClass:NSDictionary.class] ? result[@"access_code"] : nil;
    NSURL *url = [address isKindOfClass:NSString.class] ? [NSURL URLWithString:address] : nil;
    if (![self allowedURL:url] || ![code isKindOfClass:NSString.class] || [code length] != 43 ||
        [code rangeOfString:@"[^A-Za-z0-9_-]" options:NSRegularExpressionSearch].location != NSNotFound) {
        [self fail:@"startup-address"];
        return;
    }
    self.launchURL = url;
    self.accessCode = code;
    NSURLSessionConfiguration *config = NSURLSessionConfiguration.ephemeralSessionConfiguration;
    config.connectionProxyDictionary = @{};
    config.HTTPShouldSetCookies = NO;
    config.timeoutIntervalForRequest = 1;
    self.probe = [NSURLSession sessionWithConfiguration:config delegate:self delegateQueue:nil];
    [self verifyListener:0];
}

- (BOOL)allowedURL:(NSURL *)url {
    return [url.scheme isEqualToString:@"http"] && [url.host isEqualToString:@"127.0.0.1"] &&
        url.port.integerValue == self.port && [url.path isEqualToString:@"/"] && !url.user && !url.password &&
        !url.query && !url.fragment;
}

- (void)verifyListener:(NSUInteger)attempt {
    if (self.stopping) return;
    if (!self.listener.running || attempt >= 30) { [self fail:@"listener-proof"]; return; }
    NSMutableURLRequest *request = [NSMutableURLRequest requestWithURL:self.launchURL];
    request.HTTPMethod = @"HEAD";
    [[self.probe dataTaskWithRequest:request completionHandler:^(NSData *data, NSURLResponse *response, NSError *error) {
        (void)data; (void)error;
        dispatch_async(dispatch_get_main_queue(), ^{
            if (self.stopping) return;
            NSHTTPURLResponse *http = [response isKindOfClass:NSHTTPURLResponse.class] ? (id)response : nil;
            if (self.listener.running && http.statusCode == 200 &&
                [[http valueForHTTPHeaderField:@"X-Citadel-Desktop-Proof"] isEqualToString:self.proof]) {
                [self.probe finishTasksAndInvalidate];
                self.probe = nil;
                [self showWorkstation];
            } else {
                dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 100 * NSEC_PER_MSEC), dispatch_get_main_queue(), ^{
                    [self verifyListener:attempt + 1];
                });
            }
        });
    }] resume];
}

- (void)URLSession:(NSURLSession *)session task:(NSURLSessionTask *)task
    willPerformHTTPRedirection:(NSHTTPURLResponse *)response newRequest:(NSURLRequest *)request
             completionHandler:(void (^)(NSURLRequest *))completionHandler {
    (void)session; (void)task; (void)response; (void)request;
    completionHandler(nil);
}

- (void)showWorkstation {
    WKWebViewConfiguration *config = [WKWebViewConfiguration new];
    config.applicationNameForUserAgent = @"CitadelDesktop";
    config.websiteDataStore = WKWebsiteDataStore.nonPersistentDataStore;
    self.webView = [[WKWebView alloc] initWithFrame:NSMakeRect(0, 0, 1100, 740) configuration:config];
    self.webView.navigationDelegate = self;
    self.webView.allowsLinkPreview = NO;
    if (!self.verifyMode) {
        self.window = [[NSWindow alloc] initWithContentRect:self.webView.frame
            styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskMiniaturizable | NSWindowStyleMaskResizable
              backing:NSBackingStoreBuffered defer:NO];
        self.window.title = @"Citadel";
        self.window.contentView = self.webView;
        [self.window center];
        [self.window makeKeyAndOrderFront:nil];
        [NSApp activateIgnoringOtherApps:YES];
    }
    [self.webView loadRequest:[NSURLRequest requestWithURL:self.launchURL
                                              cachePolicy:NSURLRequestReloadIgnoringLocalCacheData timeoutInterval:WorkstationLoadSeconds]];
    if (self.verifyMode) dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)WorkstationLoadSeconds * NSEC_PER_SEC), dispatch_get_main_queue(), ^{
        if (!self.stopping) [self fail:@"page-timeout"];
    });
}

- (void)webView:(WKWebView *)webView decidePolicyForNavigationAction:(WKNavigationAction *)action
    decisionHandler:(void (^)(WKNavigationActionPolicy))decide {
    (void)webView;
    NSURL *url = action.request.URL;
    BOOL valid = [self allowedURL:url] && action.targetFrame.isMainFrame;
    decide(valid ? WKNavigationActionPolicyAllow : WKNavigationActionPolicyCancel);
}

- (void)webView:(WKWebView *)webView decidePolicyForNavigationResponse:(WKNavigationResponse *)response
    decisionHandler:(void (^)(WKNavigationResponsePolicy))decide {
    (void)webView;
    BOOL valid = response.isForMainFrame && [self allowedURL:response.response.URL] &&
        [response.response isKindOfClass:NSHTTPURLResponse.class] &&
        ((NSHTTPURLResponse *)response.response).statusCode == 200 &&
        [[(NSHTTPURLResponse *)response.response valueForHTTPHeaderField:@"X-Citadel-Desktop-Proof"]
            isEqualToString:self.proof];
    decide(valid ? WKNavigationResponsePolicyAllow : WKNavigationResponsePolicyCancel);
    if (!valid) [self fail:@"navigation-response"];
}

- (void)webView:(WKWebView *)webView didFinishNavigation:(WKNavigation *)navigation {
    (void)navigation;
    if (self.stopping || ![self allowedURL:webView.URL]) return;
    [webView callAsyncJavaScript:@"await connectWorkstation(code);" arguments:@{@"code": self.accessCode}
                         inFrame:nil inContentWorld:WKContentWorld.pageWorld completionHandler:^(id result, NSError *error) {
        (void)result;
        if (self.stopping) return;
        if (error) { [self fail:@"workstation-connection"]; return; }
        if (self.verifyMode) [self checkWorkstation];
    }];
}

- (void)checkWorkstation {
    if (self.stopping) return;
    NSString *ready = @"document.title === 'Citadel' && location.hash === '' && "
        @"navigator.userAgent.includes('CitadelDesktop') && typeof showCourier === 'function' && "
        @"typeof showRecovery === 'function' && document.querySelector('#connect').hidden && "
        @"document.querySelector('#vault').options.length > 0";
    [self.webView evaluateJavaScript:ready completionHandler:^(id result, NSError *error) {
        if (self.stopping) return;
        if (error || ![result isKindOfClass:NSNumber.class]) { [self fail:@"workstation-content"]; return; }
        if (![result boolValue]) {
            dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 100 * NSEC_PER_MSEC), dispatch_get_main_queue(), ^{
                [self checkWorkstation];
            });
            return;
        }
        self.verifiedWorkstation = YES;
        if (self.verificationLockEvent) [self verifySystemLock];
        else [NSApp terminate:self];
    }];
}

- (void)deliverVerificationLockEvent {
    if ([self.verificationLockEvent isEqualToString:@"screen"]) {
        [self systemLockEvent:[NSNotification notificationWithName:ScreenLockedNotification object:nil]];
    } else {
        NSString *name = [self.verificationLockEvent isEqualToString:@"sleep"]
            ? NSWorkspaceWillSleepNotification : NSWorkspaceSessionDidResignActiveNotification;
        [NSWorkspace.sharedWorkspace.notificationCenter postNotificationName:name object:nil];
    }
}

- (void)verifySystemLock {
    BOOL sleep = [self.verificationLockEvent isEqualToString:@"sleep"];
    NSMenuItem *item = [self.protectionMenu itemAtIndex:sleep ? 0 : 1];
    NSMenuItem *other = [self.protectionMenu itemAtIndex:sleep ? 1 : 0];
    NSString *key = item.representedObject;
    if (![self validateMenuItem:item] || item.state != NSControlStateValueOn ||
        ![NSApp sendAction:item.action to:item.target from:item] || item.state != NSControlStateValueOff ||
        ![[self.preferences persistentDomainForName:self.verificationPreferencesDomain][key] isEqual:@NO] ||
        ![self validateMenuItem:other] || other.state != NSControlStateValueOn) {
        [self fail:@"disable-system-lock-setting"];
        return;
    }
    [self deliverVerificationLockEvent];
    if (self.stopping || !self.listener.running || !self.webView) {
        [self fail:@"disabled-system-lock"];
        return;
    }
    if (![NSApp sendAction:item.action to:item.target from:item] || item.state != NSControlStateValueOn ||
        ![[self.preferences persistentDomainForName:self.verificationPreferencesDomain][key] isEqual:@YES]) {
        [self fail:@"enable-system-lock-setting"];
        return;
    }
    self.verificationSettingsExercised = YES;
    [self deliverVerificationLockEvent];
    if (!self.systemProtectionTriggered) [self fail:@"enabled-system-lock"];
}

- (void)webView:(WKWebView *)webView didFailProvisionalNavigation:(WKNavigation *)navigation withError:(NSError *)error {
    (void)webView; (void)navigation;
    if (!self.stopping && error.code != NSURLErrorCancelled) [self fail:@"navigation"];
}

- (BOOL)stop {
    if (self.stopping) return !self.listener.running;
    self.stopping = YES;
    [self.probe invalidateAndCancel];
    self.probe = nil;
    [self.webView stopLoading];
    self.window.contentView = nil;
    self.webView = nil;
    self.launchURL = nil;
    self.accessCode = nil;
    self.proof = nil;
    if (self.verificationPreferencesDomain) {
        [self.preferences removePersistentDomainForName:self.verificationPreferencesDomain];
    }
    if (!self.listener.running) return YES;
    pid_t host = self.listener.processIdentifier;
    BOOL isolatedGroup = getpgid(host) == host;
    [self.listener terminate];
    for (int i = 0; i < 60 && self.listener.running; i++) usleep(50000);
    if (self.listener.running && isolatedGroup) {
        kill(-host, SIGKILL);
        for (int i = 0; i < 20 && self.listener.running; i++) usleep(50000);
    }
    return !self.listener.running;
}

- (void)fail:(NSString *)reason {
    if (self.stopping) return;
    [self stop];
    if (self.verifyMode) fprintf(stderr, "Citadel desktop verification failed (%s).\n", reason.UTF8String);
    if (!self.verifyMode) {
        NSAlert *alert = [NSAlert new];
        alert.messageText = @"Citadel could not open its local workstation.";
        alert.informativeText = @"Check the local installation and vault directory permissions.";
        [alert runModal];
    }
    exit(1);
}

- (BOOL)applicationShouldTerminateAfterLastWindowClosed:(NSApplication *)application {
    (void)application;
    return YES;
}

- (NSApplicationTerminateReply)applicationShouldTerminate:(NSApplication *)application {
    (void)application;
    BOOL stopped = [self stop];
    if (self.verifyMode) {
        if (!self.verifiedWorkstation || !stopped || self.webView || self.launchURL || self.accessCode || self.proof ||
            (self.verificationLockEvent && (!self.systemProtectionTriggered || !self.verificationSettingsExercised))) exit(1);
        printf("{\"webview_loaded\":true,\"listener_group_isolated\":true,\"listener_stopped\":true,"
               "\"protected_state_discarded\":true,\"system_lock_triggered\":%s,"
               "\"system_lock_settings_verified\":%s,\"port\":%ld}\n",
               self.systemProtectionTriggered ? "true" : "false",
               self.verificationSettingsExercised ? "true" : "false", (long)self.port);
        fflush(stdout);
    }
    return stopped || self.systemProtectionTriggered ? NSTerminateNow : NSTerminateCancel;
}
@end

int main(int argc, const char **argv) {
    @autoreleasepool {
        NSString *lockEvent = nil;
        if (argc == 3 && strcmp(argv[1], "--verify-lock") == 0) {
            NSString *event = [NSString stringWithUTF8String:argv[2]];
            if (event && [@[@"sleep", @"session", @"screen"] containsObject:event]) lockEvent = event;
        }
        BOOL verify = lockEvent != nil || (argc == 2 && strcmp(argv[1], "--verify") == 0);
        if (argc > 1 && !verify) return 2;
        NSApplication *app = NSApplication.sharedApplication;
        [app setActivationPolicy:verify ? NSApplicationActivationPolicyProhibited : NSApplicationActivationPolicyRegular];
        CitadelDesktop *desktop = [CitadelDesktop new];
        desktop.verifyMode = verify;
        desktop.verificationLockEvent = lockEvent;
        app.delegate = desktop;
        NSMenu *bar = [NSMenu new];
        NSMenuItem *application = [NSMenuItem new];
        [bar addItem:application];
        application.submenu = [[NSMenu alloc] initWithTitle:@"Citadel"];
        [desktop addProtectionSettingsToMenu:application.submenu];
        [application.submenu addItem:NSMenuItem.separatorItem];
        [application.submenu addItemWithTitle:@"Quit Citadel" action:@selector(terminate:) keyEquivalent:@"q"];
        NSMenuItem *editing = [NSMenuItem new];
        editing.submenu = [[NSMenu alloc] initWithTitle:@"Edit"];
        [editing.submenu addItemWithTitle:@"Undo" action:@selector(undo:) keyEquivalent:@"z"];
        [editing.submenu addItem:NSMenuItem.separatorItem];
        [editing.submenu addItemWithTitle:@"Cut" action:@selector(cut:) keyEquivalent:@"x"];
        [editing.submenu addItemWithTitle:@"Copy" action:@selector(copy:) keyEquivalent:@"c"];
        [editing.submenu addItemWithTitle:@"Paste" action:@selector(paste:) keyEquivalent:@"v"];
        [editing.submenu addItemWithTitle:@"Select All" action:@selector(selectAll:) keyEquivalent:@"a"];
        [bar addItem:editing];
        app.mainMenu = bar;
        [app run];
    }
    return 0;
}

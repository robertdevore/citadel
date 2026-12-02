const select = selector => document.querySelector(selector);
const inspect = selector => select(`.record-view ${selector}`);
const button = (label, scope = document) => Array.from(scope.querySelectorAll("button"))
    .find(item => item.textContent.trim() === label);
const inspectorButton = label => button(label, select(".record-view"));
const position = () => inspect('[role="status"]');

function check(value, message) {
    if (!value) throw new Error(message);
}

async function until(label, predicate) {
    const deadline = performance.now() + 10000;
    while (performance.now() < deadline) {
        const result = predicate();
        if (result) return result;
        await new Promise(resolve => setTimeout(resolve, 25));
    }
    throw new Error(`Timed out waiting for ${label}.`);
}

function choose(selector, value) {
    const element = select(selector);
    element.value = value;
    element.dispatchEvent(new Event("change", {bubbles: true}));
}

const pixel = (canvas, x, y) => Array.from(canvas.getContext("2d").getImageData(x, y, 1, 1).data);
const canvas = label => inspect(`canvas[aria-label="${label}"]`);
const focusedClick = item => { item.focus(); item.click(); };

async function open(title) {
    (await until(title, () => button(title))).click();
    await until(`${title} inspector`, () => inspect("h2")?.textContent === title);
}

async function show(format) {
    check(!inspect("canvas"), "Preview appeared before an explicit request.");
    focusedClick(await until(`${format} preview action`, () => inspectorButton(`Show ${format} preview`)));
}

await connectWorkstation(fixture.access_code);
await until("vault access", () => !select("#vault-access").hidden && !select("#access").inert &&
    select(`#vault option[value="${fixture.vault}"]`));
choose("#vault", fixture.vault);
select('#unlock input[type="password"]').value = fixture.passphrase;
select("#unlock").requestSubmit();
await until("unlocked workstation", () => !select("#workstation").hidden && !select("#workstation").inert);
select('nav button[data-view="documents"]').click();
await until("document scope", () => !select("#workstation").inert &&
    select("#view-title").textContent === "Documents" &&
    select(`#compartment option[value="${fixture.compartment}"]`));
choose("#compartment", fixture.compartment);
await until("selected image scope", () => !select("#workstation").inert &&
    select("#context-compartment").textContent === "Verified images");

await open("TIFF pages");
await show("TIFF");
const first = await until("TIFF page 1", () => canvas("TIFF page 1"));
check(Math.abs(pixel(first, 1, 1)[0] - 25) <= 8, "TIFF page 1 pixels differ.");
await until("TIFF initial focus", () => document.activeElement === position());
focusedClick(inspectorButton("Next page"));
const second = await until("TIFF page 2", () => canvas("TIFF page 2"));
check(Math.abs(pixel(second, 1, 1)[0] - 190) <= 8, "TIFF page 2 pixels differ.");
await until("TIFF last-page focus", () => document.activeElement === position());
check(position()?.textContent === "Page 2 of 2" && inspectorButton("Next page").disabled,
    "TIFF final position is wrong.");
focusedClick(inspectorButton("Previous page"));
await until("return to TIFF page 1", () => canvas("TIFF page 1"));

await open("GIF frames");
await show("GIF");
const colors = number => [[0, 0], [7, 3], [3, 2]].map(([x, y]) => pixel(canvas(`GIF frame ${number}`), x, y));
const red = [255, 0, 0, 255], blue = [0, 0, 255, 255], green = [0, 255, 0, 255];
const equal = (a, b) => JSON.stringify(a) === JSON.stringify(b);
await until("GIF frame 1", () => canvas("GIF frame 1"));
check(equal(colors(1), [red, red, red]), "GIF initial composition differs.");
focusedClick(inspectorButton("Next frame"));
await until("GIF frame 2", () => canvas("GIF frame 2"));
check(equal(colors(2), [red, blue, red]), "GIF offset composition differs.");
focusedClick(inspectorButton("Next frame"));
await until("GIF frame 3", () => canvas("GIF frame 3"));
check(equal(colors(3), [red, red, green]), "GIF restore-to-previous composition differs.");
await until("GIF last-frame focus", () => document.activeElement === position());

const sequence = [];
const status = position();
const observe = new MutationObserver(() => sequence.push(status.textContent));
observe.observe(status, {childList: true});
inspectorButton("Play GIF once").click();
await until("GIF playback completion", () => sequence.length === 3 && inspectorButton("Play GIF once"));
observe.disconnect();
check(equal(sequence, ["Frame 1 of 3", "Frame 2 of 3", "Frame 3 of 3"]), "GIF playback order differs.");
check(equal(colors(3), [red, red, green]), "GIF playback final composition differs.");

inspectorButton("Play GIF once").click();
check(activeGifPlayback, "GIF playback did not start before switching documents.");
await open("TIFF pages");
check(!activeGifPlayback && !inspect("canvas"), "Changing documents retained the GIF playback.");

await open("GIF frames");
await show("GIF");
await until("GIF frame before locking", () => canvas("GIF frame 1"));
inspectorButton("Play GIF once").click();
check(activeGifPlayback, "GIF playback did not start before locking.");
button("Lock").click();
await until("cleared content after lock", () => select("#results").children.length === 0);
check(!activeGifPlayback, "Locking retained GIF playback.");

return {tiff_pages: 2, gif_frames: 3, playback: sequence, document_switch_cancels: true, lock_cancels: true,
    preview_focus: true, user_agent: navigator.userAgent};

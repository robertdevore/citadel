# Citadel · Two records. Two readings.

[Watch the 27-second film](Citadel.mp4) · [Try the v0.1.0 demo](../../docs/release-0.1.0.md)

The field log says 42. The dispatch sheet says 51. Follow the discrepancy from the original record to the evidence board and the report. Both readings stay disputed in this synthetic case.

## Picture and sound

The film uses seven captures from the v0.1.0 workstation running offline in Chromium. The camera follows the original interface. The colored emphasis, headings and transitions are film graphics. The shield comes from the workstation's [Tabler icons](../../ui/tabler-icons.LICENSE). The instrumental score is an original Sound generation.

## Render

Use Node 26, FFmpeg with libx264 and the macOS fonts Arial Bold, DIN Condensed Bold and SF Mono. Run these commands from this directory.

```sh
npm ci
./render.sh
```

Bloodshot at revision a08a238 with Blood 0.0.23 drives the cuts, reveals, camera moves, highlights and transitions at 24 fps. The render reads 648 saved poses from that timeline. To change the timing, edit `citadel.blood` and run `BLOODSHOT=/path/to/disposable/bloodshot ./clock.sh` with a configured Bloodshot checkout. The script copies the scene into that checkout. Then render again.

To refresh the screenshots, use the Citadel v0.1.0 workstation build and its Python Playwright test dependencies. Run `python3 capture.py` on an Intel Mac. The capture uses a temporary demo vault. Timestamps and record identifiers will vary.

[Watch on Cloudflare Workers](https://citadel-film-cfe2affd.devio-digital.workers.dev/) · [Download MP4](https://citadel-film-cfe2affd.devio-digital.workers.dev/Citadel.mp4)

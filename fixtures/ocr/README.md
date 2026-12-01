# Synthetic OCR fixture

`calibration.png` is an 840 × 240 RGB image. It contains the fictional line `MERIDIAN CALIBRATION 42` in black, set with the Bitstream Vera Sans font. The image contains pixels only. The integration tests reuse its PNG pixel stream on page two of a synthetic PDF with a separate embedded-text page.

`calibration.jpg` contains the same synthetic image encoded at JPEG quality 92. Tests embed it as a `DCTDecode` scan to exercise preview, redaction and optional OCR through the document worker.

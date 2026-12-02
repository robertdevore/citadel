# Synthetic OCR fixture

`calibration.png` is an 840 × 240 RGB image. It contains the fictional line `MERIDIAN CALIBRATION 42` in black, set with the Bitstream Vera Sans font. The image contains pixels only. The integration tests reuse its PNG pixel stream on page two of a synthetic PDF with a separate embedded-text page.

`calibration.jpg` contains the same synthetic image encoded at JPEG quality 92. Tests embed it as a `DCTDecode` scan to exercise preview, redaction and optional OCR through the document worker.

`calibration-right-top.jpg` and `calibration-right-bottom.jpg` contain the same text with the pixels transformed opposite to the stored EXIF orientation. The tags are 6 (90° clockwise) and 7 (transverse), respectively. Both use JPEG quality 92. The optional OCR fixture checks the original digest and cites the recognized text as an Image segment.

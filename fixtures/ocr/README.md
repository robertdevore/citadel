# Synthetic OCR fixture

`calibration.png` is an 840 × 240 RGB image. It contains the fictional line `MERIDIAN CALIBRATION 42` in black, set with the Bitstream Vera Sans font. The image contains pixels only. The integration tests reuse its PNG pixel stream on page two of a synthetic PDF with a separate embedded-text page.

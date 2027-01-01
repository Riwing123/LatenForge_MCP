# Color management

[简体中文](color-management.zh-CN.md) · [SDK and MCP](bridge.md#color-management) · [Repeatable checks](../VALIDATION.md#rawtherapee-development-and-color-management)

## Development and input profiles

A RAW import starts with RawTherapee 5.13 and its Standard Film Curve profile. Use **Darkroom → View reference** to inspect Standard, Neutral and Unclipped without changing the edit. The **Processing profile** controls replace the current recipe. PP3 import and export apply to global development. See [the engine contract](rawtherapee.md) for supported settings, limitations and reproducible checks.

The color inspector and Codex use the same recipe. Manual exposure disables auto exposure. Editing temperature in kelvin or green gain selects custom white balance. Increasing Highlights darkens highlights. Native curves, HSV, sharpening, noise reduction and Lensfun tools operate before local editing. Check mask alignment after lens corrections. Wait for a full render and inspect at 100% for fine details.

Tagged RGB and supported gray and CMYK images are converted through their input profiles. Untagged RGB defaults to sRGB. Reassign a missing or incorrect RGB input profile before the first RT render. Import target RGB or CMYK profiles using the local ICC picker (8 MiB maximum). A 32-bit linear Rec.2020 working image and a 16-bit sRGB display master serve different consumers. An RGB16 algorithm, LUT or protected area can require sRGB compositing. For a wide-gamut algorithm use [the float worker interface](bridge.md#color-management).


### Proof before export

- **Normal** shows the current edit. **Proof** converts to the destination and back to the selected sRGB or Display P3 canvas. The browser and operating system handle the tagged preview. Wide-gamut display depends on the whole display chain. Physical calibration and print validation are separate tasks.
- **Compare proof** keeps the edited image on the left and the simulated destination on the right, with matched crops and lossless previews. **Compare warnings** reveals the underlying unmarked view. Drag the divider or focus it and use the arrow keys. Sampling exits the comparison. In Normal mode you can compare the original again.
- **Clip** colors channel highlights orange and shadows light blue. Pure white and black use red and deep blue. Added endpoints are counted against an ungraded rendering with the same master and geometry. **8-bit before compression** includes the chosen rounding or dithering but excludes final resizing and codec losses.
- **Gamut** marks out-of-range samples in magenta. Matrix profiles are tested in destination primaries. Complex LUT and CMYK profiles use a round-trip estimate that can include tone and black-point differences.
- Histograms have 256 bins per destination channel. CMYK reports include peak total ink. Clipping for CMYK refers to the RGB proof. Paper and ink simulation affects the return transform only. Check the acceptable ink limit with the print provider.
- The preview report uses at most 1,200 pixels on the long edge. A full check measures endpoints and gamut across the original canvas. [CIEDE2000](https://hajim.rochester.edu/ece/sites/gsharma/ciede2000/) measures the output transform on up to 4,096 D50 Lab samples. It cannot assess the physical monitor or artistic intent.

The default is perceptual with black-point compensation. Relative colorimetric, absolute colorimetric and saturation are also available. Absolute disables black-point compensation. Actual behavior depends on the [Little CMS](https://github.com/mm2/Little-CMS) transform and profile tables.

### File compatibility

Choose **Match proof** in Export or set a separate target. Warning overlays, sample markers and paper simulation are excluded. Non-sRGB color output requires an embedded profile. JPEG and WebP use RGB8. PNG and PSD allow RGB8/16. TIFF supports RGB8/16, CMYK8/16, and 32-bit linear Rec.2020. The built-in linear profile is unavailable at 8 bits. Optional deterministic RGB8 dithering leaves alpha and masks unchanged. RGB color rounds to the nearest 8-bit level.

**32-bit TIFF** normally encodes the current graded edit in linear Rec.2020. Selecting the RT master with its current PP3 bypasses all later studio adjustments, geometry, LUTs, algorithms, layers and protection. Keep the original dimensions to preserve its samples. Neither TIFF mode recreates a camera mosaic or a Camera Raw adjustment history.

The native layer stack composites fills, patches and repairs in the selected RGB output space. Unmasked areas keep their original gamut. The float and CMYK workflows composite in linear Rec.2020 before final encoding or ink separation. Partial coverage and blend modes can change with the target space. The conversion difference metric includes these effects. Native protection references the immutable frozen revision for non-sRGB output. Older locks and locks on custom algorithms use their frozen sRGB image without rerunning user code.

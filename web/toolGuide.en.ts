// The Chinese text shown in the inspector is also the agent's source of truth.
export const policyEn = `The agent decides when to use ImageGen within the requested edit. No separate request or confirmation is needed. Respect user constraints on authenticity, tools and scope. Inspect the current image via pc_view. Example coordinates are illustrative. A photo-specific algorithm can be the first choice.

Consider patch.tone for exposure and color. Local exposure and saturation use a mask. Develop again only when the underlying base needs adjustment. Segmentation and strokes create masks. Landmarks locate features. Use pc_design with points or pc_field for geometry. For complex lighting or texture, use a custom algorithm via Studio.install and preserve existing edits.

Skip ImageGen when local methods reliably meet the goal. For blemishes, dust, scratches or wires, inspect a full-resolution crop, use small patch.heal strokes where texture continues, and split strokes at edges. Sample matching areas of the same photo or use a custom algorithm for complex textures. Preserve moles, freckles, pores and identity unless specifically targeted.

For local additions, occluded structures with no reliable source samples or a necessary new reference, weigh quality gains against distortion and cost. Use ImageGen directly when it offers a clear advantage. Heal wires against clear sky locally. Consider generating missing architectural detail behind an obstruction.

Removal wording, a supplied reference, a missing tool or a failed attempt alone never justify switching to ImageGen. Reuse suitable results. Identify the problem and change the approach before retrying.

For compositing, use only the necessary crop. Apply through a mask and check edges, unselected pixels and protected areas. Never replace the photo with a generated full image. When using generation, briefly identify its purpose and extent and distinguish invented details from the original record.`

type Guide = [when:string, input:string, output:string, avoid:string, fallback:string]
export const guideEn: Record<string,Guide>={
 'OpenCV · 局部修复': [
  'Small marks with usable surrounding texture. Split wires at intersecting edges.',
  'Full-size spots [x,y,radius] or strokes with points and radius. Preview the patch via pc_view.',
  'A 16-bit repair layer with adjustable opacity. The active selection is preserved.',
  'Targets must be located first. Large areas, eyelashes and repeating patterns may smear.',
  'Reduce the radius, sample matching texture in the same photo or write a custom algorithm.'
 ],
 darktable: [
  'RAW white balance, exposure, highlights and existing development recipes.',
  'Unchanged source and a module stack or stored XMP identifier.',
  'A new 16-bit base under the existing adjustments, masks and layers.',
  'Keep the canvas size and verify downstream edits. Excessive for a local blemish.',
  'Check RAW channels with LibRaw or adjust patch.tone on the current base.'
 ],
 LibRaw: [
  'Check whether the sensor captured detail in bright areas.',
  'RAW source and an inspection mode. Use unpack only for sample data.',
  'Read-only sensor data in unrotated coordinates.',
  'Cannot change exposure or recover clipped data. JPEG and PNG have no sensor samples.',
  'Compare base and current in pc_view, then adjust development or local exposure.'
 ],
 'HQ-SAM': [
  'Isolate or protect one person, flower or object with a distinct outline.',
  'Normalized points [x,y,1 for foreground or 0 for exclusion] or box [left,top,right,bottom].',
  'Updates the mask. Check mask or overlay. keep=false clears previous strokes.',
  'A box is a hint. Fine lines may be missed. Segmentation cannot fill pixels.',
  'Add negative points or paint corrections, then refine the boundary if needed.'
 ],
 'OpenCV · 引导滤波': [
  'Minor mask spill or jagged edges along clear brightness changes.',
  'An existing selection aligned to the underlying image.',
  'A flattened mask aligned to local brightness edges.',
  'Cannot locate a subject or repair pixels. Fine hair and similar tones may merge.',
  'Reselect the subject, paint the edge or try ViTMatte for partial transparency.'
 ],
 ViTMatte: [
  'Fine hair, fur and partially transparent edges after rough selection.',
  'A mask with clear foreground and background areas.',
  'A flattened alpha mask with estimated coverage at uncertain edges.',
  'Tiny selections may lack enough foreground. Cannot detect objects from scratch or heal blemishes.',
  'Build up the mask with HQ-SAM or strokes. Use a path or guided filter on hard edges.'
 ],
 'MediaPipe · 人像分割': [
  'Grade or protect a portrait region by class.',
  'A visible person and one class. Check any existing strokes.',
  'An updated class mask that may include several people. Check eyes, lips and clothing edges.',
  'Cannot distinguish individuals or detect blemishes. Face coverage includes more than skin.',
  'Select a person with HQ-SAM, subtract protected features and target individual marks separately.'
 ],
 'MediaPipe · 人脸关键点': [
  'Locate eyes, lips and face contours to protect or reshape them.',
  'A document and a visual check of person and side.',
  'Normalized landmarks on the developed base. Scale to canvas pixels and recheck after warps.',
  'No masks or blemish detection. Small, occluded or side faces may be inaccurate.',
  'Locate manually in a crop. Use pc_design for geometry or separate repair strokes for blemishes.'
 ],
 'MediaPipe · 姿态关键点': [
  'Assess shoulder and hip alignment before adjusting proportions.',
  'A document and a visual check of people, joints and sides.',
  'Normalized joints per person on the developed base. Scale to pixels for warp anchors.',
  'The skeleton omits body contours. Overlap, loose clothes and cropping can distort estimates.',
  'Place points manually, pin the background and check warp_diff.'
 ],
 'ONNX Runtime': [
  'Automatic execution of HQ-SAM and ViTMatte.',
  'A compatible backend, model weights and input tensors.',
  'Features or coverage for the mask tools.',
  'The runtime alone provides no weights or direct editing interface.',
  'Inspect pc_compute and use paths or brush strokes if a model is unavailable.'
 ],
 PyOpenCL: [
  'Supported operations on an available OpenCL device.',
  'Working drivers, sufficient memory and a supported operation.',
  'Rendered pixels or masks for the studio.',
  'Does not handle semantic analysis or general Python acceleration.',
  'Inspect pc_compute and use the CPU rendering path.'
 ],
 aggdraw: [
  'Precise selections along hard boundaries and architecture.',
  'A closed absolute path in canvas pixels using M, L, C and Z.',
  'Antialiased coverage to add or subtract from a selection.',
  'No automatic recognition or general SVG file support.',
  'Segment natural contours first and refine with a brush.'
 ],
 Pillow: [
  'Raster import, color conversion and sharing formats.',
  'A supported image, color profile and encoding settings.',
  'Decoded pixels or encoded output with the selected profile.',
  'Cannot inspect sensor clipping or recognize subjects.',
  'Use LibRaw for sensor inspection or 16-bit TIFF for high precision.'
 ],
 tifffile: [
  'Developed image import and high-precision TIFF delivery.',
  'Compatible pixels, bit depth and compression options.',
  'TIFF data with verifiable dimensions and depth.',
  'Does not store editable studio recipes or Photoshop layers.',
  'Export PSD for layers or XMP for a development recipe.'
 ]
}

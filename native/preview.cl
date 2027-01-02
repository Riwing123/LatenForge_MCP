// Interactive display only. Tables and primaries come from Little CMS for
// the two fixed, matrix/TRC profiles. Never use these kernels for proofs.
// Keep a 16-bit boundary between layers like native/core.cpp. Healing is
// evaluated separately by OpenCV, which needs the original sampling regions.
__kernel void blendLayer(__global ushort* rgb, __global const ushort* over,
                         __global const ushort* mask, float opacity, int mode, int solid) {
    size_t i = get_global_id(0);
    if (!mask[i]) return;
    float3 a = convert_float3(vload3(i, rgb)) / 65535.0f;
    float3 b = convert_float3(vload3(solid ? 0 : i, over)) / 65535.0f;
    if (mode == 1) b = 1.0f - (1.0f-a)*(1.0f-b);
    if (mode == 2) b *= a;
    float3 value = mix(a, b, opacity*(mask[i]/65535.0f));
    vstore3(convert_ushort3_sat_rtz(value*65535.0f+0.5f), i, rgb);
}

__kernel void toWorking(__global const ushort* rgb, __global const float* primaries,
                        __global float* linear) {
    size_t i = get_global_id(0);
    ushort3 v = vload3(i, rgb);
    float3 a = vload3(v.x, primaries);
    float3 b = vload3(65536u + v.y, primaries);
    float3 c = vload3(131072u + v.z, primaries);
    vstore3(a + b + c, i, linear);
}

__kernel void toDisplay(__global const float* linear, __global const float* inverse,
                        __global const ushort* curves, __global ushort* rgb) {
    size_t i = get_global_id(0);
    float3 v = vload3(i, linear);
    float3 c = v.x * vload3(0, inverse) + v.y * vload3(1, inverse) + v.z * vload3(2, inverse);
    uint3 k = convert_uint3_rte(clamp(c, 0.0f, 1.0f) * 65535.0f);
    vstore3((ushort3)(curves[3*k.x], curves[3*k.y+1], curves[3*k.z+2]), i, rgb);
}

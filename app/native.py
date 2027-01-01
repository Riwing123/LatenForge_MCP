"""C ABI for the PhotoCore renderer. All sizes are in pixels."""
import ctypes as ct
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
native=ct.CDLL(str(ROOT/'build/rt/photocore_rt.dll'))
P=ct.c_void_p
I=ct.c_int
native.measure16.argtypes=[P,P,P,I,I,I,I,I,P,P,P]
native.measureSensor.argtypes=[P,I,I,I,I,I,P,P,P]
native.countGamut.argtypes=[P,I,P,P,P]
native.deltaE00.argtypes=[P,P,P,I,P]
native.deltaE00.restype=None
native.renderLocal.argtypes=[P]+[I]*6+[ct.c_float,ct.c_float,P,I,I,I,P,P,I,I,I,I,P,P]
native.blend16.argtypes=[P,P,P,I,ct.c_float,I]
native.blendFloat.argtypes=native.blend16.argtypes
native.fill16.argtypes=native.blend16.argtypes
native.fillFloat.argtypes=native.blend16.argtypes
native.cube16.argtypes=[P,I,P,I,ct.c_float]
native.mask_sample16.argtypes=[P]+[I]*8+[P]
native.mask_stamp16.argtypes=[P,I,P,I,I,I,P,I]
native.mask_invert16.argtypes=[P,I]
native.mask_feather16.argtypes=[P,P,I,I,I]
for fn in (native.renderLocal,native.blend16,native.blendFloat,native.cube16,native.mask_sample16,
           native.fill16,native.fillFloat,native.mask_stamp16,native.mask_invert16,native.mask_feather16):
    fn.restype=None

"""C ABI for the PhotoCore renderer. All sizes are in pixels."""
import ctypes as ct
from .media import ROOT

native=ct.CDLL(str(ROOT/'build/photocore_v4.dll'))
P=ct.c_void_p
I=ct.c_int
native.render16.argtypes=[P]+[I]*6+[P,P,I,I,I,P,P,I,I,I,I,P,P]
native.blend16.argtypes=[P,P,P,I,ct.c_float,I]
native.cube16.argtypes=[P,I,P,I,ct.c_float]
native.mask_sample16.argtypes=[P]+[I]*8+[P]
native.mask_stamp16.argtypes=[P,I,P,I,I,I,P,I]
native.mask_invert16.argtypes=[P,I]
native.mask_feather16.argtypes=[P,P,I,I,I]
for fn in (native.render16,native.blend16,native.cube16,native.mask_sample16,
           native.mask_stamp16,native.mask_invert16,native.mask_feather16):
    fn.restype=None

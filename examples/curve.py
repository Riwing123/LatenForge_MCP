"""Per-channel RGB16 curve. Works at preview and document resolution."""
import numpy as np

def render(image, params):
    x = np.linspace(0, 1, 65536)
    amount = np.clip(params['lift'], -100, 100) * .003
    pivot = np.clip(params['pivot'], .05, .95)
    y = x + 4 * amount * x * (1 - x) * np.exp(-9 * (x - pivot)**2)
    table = np.rint(y.clip(0, 1) * 65535).astype(np.uint16)
    return table[image]

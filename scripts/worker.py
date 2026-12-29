"""Trusted local code only. -I isolates imports, not OS access."""
import json,runpy,sys
import numpy as np
image=np.load('input.npy',allow_pickle=False)
params=json.load(open('params.json'))
render=runpy.run_path(sys.argv[1])['render']
np.save('output.npy',render(image,params),allow_pickle=False)

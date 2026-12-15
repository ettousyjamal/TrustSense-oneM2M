"""Build a Kaggle GPU notebook from src/ts_run.py (+ src/ts_core.py inlined).
Usage: python3 scripts/build_run.py NAME TAG 'DATASETS' 'SEEDS' [RUN_MSTL]
  e.g. python3 scripts/build_run.py ts-rv2-melb rvmelb '["melb"]' '[1, 2, 3]' True
Set KAGGLE_USER to your Kaggle user name before `kaggle kernels push -p kaggle/NAME`."""
import json, os, sys, subprocess
name, tag, ds, seeds = sys.argv[1:5]
run_mstl = sys.argv[5] if len(sys.argv) > 5 else "True"
src = open("src/ts_run.py").read().replace("__CORE__", open("src/ts_core.py").read()) \
    .replace("__DATASETS__", ds).replace("__SEEDS__", seeds).replace("__TAG__", tag).replace("__RUN_MSTL__", run_mstl)
d = f"kaggle/{name}"; os.makedirs(d, exist_ok=True)
open(f"{d}/{name}.py", "w").write(src)
subprocess.run(["python3", "-I", "scripts/py2ipynb.py", f"{d}/{name}.py", f"{d}/{name}.ipynb"], check=True)
os.remove(f"{d}/{name}.py")
json.dump({"id": f"{os.environ.get('KAGGLE_USER', 'your-kaggle-user')}/{name}", "title": name, "code_file": f"{name}.ipynb", "language": "python",
           "kernel_type": "notebook", "is_private": True, "enable_gpu": True, "machine_shape": "NvidiaTeslaT4",
           "enable_internet": True, "dataset_sources": [], "competition_sources": [], "kernel_sources": []},
          open(f"{d}/kernel-metadata.json", "w"), indent=1)
print("built", d)

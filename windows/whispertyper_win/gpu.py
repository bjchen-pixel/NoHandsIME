"""Make NVIDIA's pip-installed CUDA libraries (cuBLAS, cuDNN) loadable.

setup.bat installs nvidia-cublas-cu12 / nvidia-cudnn-cu12 into the venv only when
an NVIDIA GPU is present. CTranslate2 loads cublas64_12.dll lazily at the first
GPU transcription, so the DLL folders must be registered before that happens.
Must run before ctranslate2 / faster_whisper is imported.
"""
import glob
import os
import site


def _site_dirs():
    dirs = list(site.getsitepackages()) if hasattr(site, "getsitepackages") else []
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    dirs.append(os.path.join(here, ".venv", "Lib", "site-packages"))
    return dirs


def register_cuda_dlls():
    """Return the list of registered DLL folders (empty when no CUDA libs are installed)."""
    found = []
    for site_dir in _site_dirs():
        for bin_dir in glob.glob(os.path.join(site_dir, "nvidia", "*", "bin")):
            if bin_dir in found:
                continue
            found.append(bin_dir)
            try:
                os.add_dll_directory(bin_dir)
            except (OSError, AttributeError):
                pass
            # Plain LoadLibrary calls inside CTranslate2 search PATH, not add_dll_directory.
            os.environ["PATH"] = bin_dir + os.pathsep + os.environ.get("PATH", "")
    return found


def cuda_device_count():
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count()
    except Exception:
        return 0


def cuda_compute_types():
    """Compute types the GPU supports efficiently, or None if unknown (no GPU / query failed).

    Older NVIDIA cards lack int8_float16/float16; engine_policy then picks e.g. float32
    on the GPU instead of falling all the way back to CPU.
    """
    try:
        import ctranslate2
        if ctranslate2.get_cuda_device_count() <= 0:
            return None
        return set(ctranslate2.get_supported_compute_types("cuda"))
    except Exception:
        return None

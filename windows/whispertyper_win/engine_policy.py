"""Engine selection policy (pure logic; GPU count, env and factory injected)."""
from collections import namedtuple

from .text_en import tr

Candidate = namedtuple('Candidate', 'model device compute_type')


_GPU_PREFERENCE = ("int8_float16", "float16", "int8_float32", "int8", "float32")


def _gpu_compute_type(supported):
    if supported is None:
        return "int8_float16"
    for t in _GPU_PREFERENCE:
        if t in supported:
            return t
    return None


def candidates(cuda_devices, env, cuda_compute_types=None):
    device = (env.get("WHISPERTYPER_DEVICE") or "").strip().lower()
    override = env.get("WHISPERTYPER_MODEL")
    if device == "cpu":
        return [Candidate(override or "small", "cpu", "int8")]
    if cuda_devices > 0 or device == "cuda":
        cpu = Candidate(override or "small", "cpu", "int8")
        gpu_type = _gpu_compute_type(cuda_compute_types)
        if gpu_type is None:
            return [cpu]
        return [Candidate(override or "large-v3-turbo", "cuda", gpu_type), cpu]
    return [Candidate(override or "small", "cpu", "int8")]


def load_first(cands, factory, warmup):
    failures = []
    for cand in cands:
        try:
            model = factory(cand)
            warmup(model)
        except Exception as e:
            failures.append((cand, str(e)))
            continue
        return model, cand, failures
    detail = '; '.join('%s/%s/%s: %s' % (c.model, c.device, c.compute_type, err)
                       for c, err in failures)
    raise RuntimeError('no usable speech engine (%s)' % detail)


def describe(candidate):
    where = tr('顯示卡') if candidate.device == 'cuda' else 'CPU'
    return '%s · %s' % (candidate.model, where)

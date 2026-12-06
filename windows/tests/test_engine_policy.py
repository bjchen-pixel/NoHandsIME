import unittest

import whispertyper_win  # noqa: F401
from whispertyper_win import engine_policy as ep
from whispertyper_win.engine_policy import Candidate


class CandidatesTests(unittest.TestCase):
    def test_default_with_gpu_tries_turbo_cuda_then_small_cpu(self):
        self.assertEqual(ep.candidates(1, {}), [
            Candidate("large-v3-turbo", "cuda", "int8_float16"),
            Candidate("small", "cpu", "int8")])

    def test_default_without_gpu_is_small_cpu_only(self):
        self.assertEqual(ep.candidates(0, {}), [Candidate("small", "cpu", "int8")])

    def test_device_cpu_forces_cpu_even_with_gpu(self):
        self.assertEqual(ep.candidates(1, {"WHISPERTYPER_DEVICE": "cpu"}),
                         [Candidate("small", "cpu", "int8")])

    def test_device_cpu_honours_model_override(self):
        env = {"WHISPERTYPER_DEVICE": "cpu", "WHISPERTYPER_MODEL": "base"}
        self.assertEqual(ep.candidates(1, env), [Candidate("base", "cpu", "int8")])

    def test_device_cuda_tries_cuda_even_without_detected_gpu(self):
        self.assertEqual(ep.candidates(0, {"WHISPERTYPER_DEVICE": "cuda"}), [
            Candidate("large-v3-turbo", "cuda", "int8_float16"),
            Candidate("small", "cpu", "int8")])

    def test_model_override_applies_to_gpu_and_cpu_candidates(self):
        env = {"WHISPERTYPER_MODEL": "X"}
        self.assertEqual(ep.candidates(1, env), [
            Candidate("X", "cuda", "int8_float16"), Candidate("X", "cpu", "int8")])

    def test_model_override_without_gpu_is_cpu_only(self):
        self.assertEqual(ep.candidates(0, {"WHISPERTYPER_MODEL": "X"}),
                         [Candidate("X", "cpu", "int8")])

    def test_auto_unknown_and_messy_device_values_behave_as_auto(self):
        default = ep.candidates(1, {})
        for value in ("", "  ", "auto", " AUTO ", "Auto", "tpu", "gpu"):
            with self.subTest(value=value):
                self.assertEqual(
                    ep.candidates(1, {"WHISPERTYPER_DEVICE": value}), default)
                self.assertEqual(
                    ep.candidates(0, {"WHISPERTYPER_DEVICE": value}),
                    [Candidate("small", "cpu", "int8")])

    def test_device_value_is_case_insensitive_and_stripped(self):
        self.assertEqual(ep.candidates(1, {"WHISPERTYPER_DEVICE": " CPU "}),
                         [Candidate("small", "cpu", "int8")])
        self.assertEqual(ep.candidates(0, {"WHISPERTYPER_DEVICE": " Cuda "})[0].device,
                         "cuda")

    def test_no_duplicate_candidates_in_any_combination(self):
        for gpus in (0, 1, 2):
            for device in ("", "auto", "cpu", "cuda"):
                for model in (None, "small", "large-v3-turbo", "X"):
                    env = {"WHISPERTYPER_DEVICE": device}
                    if model:
                        env["WHISPERTYPER_MODEL"] = model
                    with self.subTest(gpus=gpus, env=env):
                        got = ep.candidates(gpus, env)
                        self.assertEqual(len(got), len(set(got)))

class ComputeTypeTests(unittest.TestCase):
    def test_gpu_uses_best_supported_type_in_preference_order(self):
        cases = [
            ({"float32", "int8", "int8_float32"}, "int8_float32"),
            ({"float32"}, "float32"),
            ({"float16", "float32"}, "float16"),
            ({"float32", "int8_float16", "float16", "int8"}, "int8_float16"),
        ]
        for supported, expected in cases:
            with self.subTest(supported=supported):
                self.assertEqual(
                    ep.candidates(1, {}, cuda_compute_types=supported),
                    [Candidate("large-v3-turbo", "cuda", expected),
                     Candidate("small", "cpu", "int8")])


    def test_no_supported_gpu_type_leaves_only_cpu_candidate(self):
        for supported in (set(), {"bfloat16"}, {"int8_bfloat16", "bfloat16"}):
            with self.subTest(supported=supported):
                self.assertEqual(
                    ep.candidates(1, {}, cuda_compute_types=supported),
                    [Candidate("small", "cpu", "int8")])
                self.assertEqual(
                    ep.candidates(1, {"WHISPERTYPER_DEVICE": "cuda",
                                      "WHISPERTYPER_MODEL": "X"},
                                  cuda_compute_types=supported),
                    [Candidate("X", "cpu", "int8")])

    def test_compute_type_applies_to_device_cuda_and_model_override(self):
        supported = {"float32", "int8"}
        self.assertEqual(
            ep.candidates(0, {"WHISPERTYPER_DEVICE": "cuda"},
                          cuda_compute_types=supported),
            [Candidate("large-v3-turbo", "cuda", "int8"),
             Candidate("small", "cpu", "int8")])
        self.assertEqual(
            ep.candidates(1, {"WHISPERTYPER_MODEL": "X"},
                          cuda_compute_types=supported),
            [Candidate("X", "cuda", "int8"), Candidate("X", "cpu", "int8")])

    def test_unknown_compute_types_keeps_int8_float16_default(self):
        self.assertEqual(ep.candidates(1, {}, cuda_compute_types=None)[0],
                         Candidate("large-v3-turbo", "cuda", "int8_float16"))


class LoadFirstTests(unittest.TestCase):
    def test_returns_first_candidate_whose_factory_and_warmup_succeed(self):
        a, b = Candidate("a", "cuda", "x"), Candidate("b", "cpu", "y")
        model, cand, failures = ep.load_first(
            [a, b], lambda c: "model-" + c.model, lambda m: None)
        self.assertEqual((model, cand, failures), ("model-a", a, []))

    def test_stops_at_first_success_and_never_builds_later_candidates(self):
        a, b = Candidate("a", "cuda", "x"), Candidate("b", "cpu", "y")
        built = []

        def factory(c):
            built.append(c)
            return "model-" + c.model
        ep.load_first([a, b], factory, lambda m: None)
        self.assertEqual(built, [a])

    def test_factory_failure_falls_through_and_is_recorded(self):
        a, b = Candidate("a", "cuda", "x"), Candidate("b", "cpu", "y")

        def factory(c):
            if c is a:
                raise OSError("no cuda")
            return "model-b"
        model, cand, failures = ep.load_first([a, b], factory, lambda m: None)
        self.assertEqual((model, cand), ("model-b", b))
        self.assertEqual(failures, [(a, "no cuda")])

    def test_warmup_failure_falls_through_and_is_recorded(self):
        a, b = Candidate("a", "cuda", "x"), Candidate("b", "cpu", "y")

        def warmup(m):
            if m == "model-a":
                raise RuntimeError("cublas64_12.dll not found")
        model, cand, failures = ep.load_first(
            [a, b], lambda c: "model-" + c.model, warmup)
        self.assertEqual((model, cand), ("model-b", b))
        self.assertEqual(failures, [(a, "cublas64_12.dll not found")])

    def test_all_failing_raises_runtime_error_listing_every_candidate(self):
        a, b = Candidate("a", "cuda", "x"), Candidate("b", "cpu", "y")

        def factory(c):
            raise ValueError("boom-" + c.model)
        with self.assertRaises(RuntimeError) as ctx:
            ep.load_first([a, b], factory, lambda m: None)
        msg = str(ctx.exception)
        for needle in ("a", "cuda", "boom-a", "b", "cpu", "boom-b"):
            self.assertIn(needle, msg)

    def test_empty_candidate_list_raises_runtime_error(self):
        with self.assertRaises(RuntimeError):
            ep.load_first([], lambda c: "m", lambda m: None)

    def test_base_exceptions_are_not_swallowed(self):
        def factory(c):
            raise KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            ep.load_first([Candidate("a", "cpu", "y")], factory, lambda m: None)

class DescribeTests(unittest.TestCase):
    def test_cuda_label_says_graphics_card(self):
        self.assertEqual(ep.describe(Candidate("large-v3-turbo", "cuda", "int8_float16")),
                         "large-v3-turbo · 顯示卡")

    def test_cpu_label_says_cpu(self):
        self.assertEqual(ep.describe(Candidate("small", "cpu", "int8")), "small · CPU")


if __name__ == '__main__':
    unittest.main()

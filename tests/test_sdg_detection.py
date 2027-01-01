import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

path = Path(__file__).resolve().parents[1] / "code" / "processing" / "sdg_detection_llm.py"
spec = importlib.util.spec_from_file_location("sdg_llm", path)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

LABEL = {"sdg": 3, "confidence": 80, "evidence": "mental health", "reason": "Health outcome"}
ARTICLES = [{"id": str(i), "title": "mental health", "abstract": "Study of mental health"}
            for i in range(5)] + [{"id": "missing", "title": "", "abstract": "Unknown"}]


class TestDetection(unittest.TestCase):
    def test_parser(self):
        self.assertEqual(m.parse_labels('{"sdg_labels": []}'), [])
        self.assertEqual(m.parse_labels('```json\n' + json.dumps({"sdg_labels": [LABEL]}) + '\n```'), [LABEL])
        for bad in ['{}', '{"sdg_labels":null}', '{"sdg_labels":[{"sdg":18}]}']:
            with self.assertRaises(ValueError):
                m.parse_labels(bad)

    def test_api(self):
        def fake(req, **kwargs):
            payload = json.loads(req.data)
            self.assertEqual(payload["temperature"], 0)
            self.assertEqual(payload["max_tokens"], 1500)
            self.assertTrue(payload["chat_template_kwargs"]["enable_thinking"] is False)
            return io.BytesIO(json.dumps({"choices": [{"finish_reason": "stop",
                "message": {"content": json.dumps({"sdg_labels": [LABEL]})}}]}).encode())
        result = m.classify(ARTICLES[0], "model", "http://localhost/v1",
                            retries=1, qwen_options=True, request_fn=fake)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["sdg_labels"], [LABEL])
        def broken(*a, **k):
            raise OSError("network failure")
        failure = m.classify(ARTICLES[0], "model", "http://localhost/v1",
                             retries=1, request_fn=broken)
        self.assertEqual(failure["status"], "failed")
        self.assertIsNone(failure["sdg_labels"])

    def test_batches_resume_and_votes(self):
        calls = []
        def fake(article, *_a, **_kw):
            calls.append(article["id"])
            if article["id"] == "missing":
                return {"id": article["id"], "status": "missing_text", "sdg_labels": None}
            return {"id": article["id"], "status": "ok", "sdg_labels": [LABEL]}
        with tempfile.TemporaryDirectory() as directory:
            results = {}
            for name in m.MODELS:
                results[name] = m.run_model(ARTICLES, name, name, "http://unused/v1",
                                            directory, workers=2, batch_size=4, classifier=fake)
            self.assertEqual(len(calls), 18)
            m.run_model(ARTICLES, "gemma", "gemma", "http://unused/v1", directory,
                        workers=2, batch_size=4, classifier=fake)
            self.assertEqual(len(calls), 18)
            with self.assertRaises(ValueError):
                m.run_model(ARTICLES, "gemma", "different", "http://unused/v1", directory,
                            workers=2, batch_size=4, classifier=fake)
            rows = list(m.ensemble_rows(ARTICLES, results))
            self.assertEqual(len(rows), 6)
            self.assertEqual(rows[0]["votes"], 3)
            self.assertEqual(rows[-1]["status"], "missing_text")
            results["qwen"]["0"] = {"status": "failed", "sdg_labels": None}
            self.assertEqual(next(m.ensemble_rows(ARTICLES, results))["status"], "incomplete")

if __name__ == "__main__":
    unittest.main()

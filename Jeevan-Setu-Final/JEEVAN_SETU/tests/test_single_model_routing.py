import io
import json
import logging
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from config import Config
from chatbot.services import openrouter_service as ors
from chatbot.vision import vision_service


def _fake_http_response(payload_dict, status=200):
    class _Resp:
        def __init__(self):
            self.status = status
            self._body = json.dumps(payload_dict).encode('utf-8')

        def read(self):
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    return _Resp()


def _make_png_file():
    fd, path = tempfile.mkstemp(suffix='.png')
    os.close(fd)
    img = Image.new('RGB', (16, 16), color=(20, 90, 160))
    img.save(path, format='PNG')
    return path


class SingleModelRoutingTests(unittest.TestCase):
    REQUIRED_MODEL = 'inclusionai/lingsante-3.1-air-vl'

    def setUp(self):
        ors.reset_model_cooldowns()
        self._env_patch = patch.dict(
            os.environ,
            {
                'OPENROUTER_ENABLED': 'true',
                'OPENROUTER_PRIMARY_API_KEY': 'sk-or-test-primary-123456',
                'OPENROUTER_SECONDARY_API_KEY': '',
                'OPENROUTER_MODEL': self.REQUIRED_MODEL,
                'OPENROUTER_MODEL_FALLBACK_ENABLED': 'true',
                'OPENROUTER_TEXT_FALLBACK_MODELS': 'google/gemma-4-26b-a4b-it:free,nvidia/nemotron-3.5-super-vl:free',
                'OPENROUTER_VISION_FALLBACK_MODELS': 'google/gemma-4-26b-a4b-it:free,nvidia/nemotron-3.5-super-vl:free',
                'OPENROUTER_MAX_RETRIES_PER_MODEL': '0',
                'ALLOW_EXTERNAL_PATIENT_VISION': 'true',
            },
            clear=False,
        )
        self._env_patch.start()
        self.addCleanup(self._env_patch.stop)

    def test_a_general_chatbot_uses_only_gemma_4_31b(self):
        seen_models = []

        def fake_urlopen(req, timeout=15):
            body = json.loads(req.data.decode('utf-8'))
            seen_models.append(body['model'])
            return _fake_http_response({
                'model': self.REQUIRED_MODEL,
                'choices': [{'message': {'content': 'Antibiotics treat bacterial infections such as pneumonia and UTIs, not viral infections.'}}],
            })

        with patch('urllib.request.urlopen', side_effect=fake_urlopen):
            ok, text, meta = ors.query_openrouter_gemini('What do antibiotics treat?', mode='general')

        self.assertTrue(ok)
        self.assertEqual(seen_models, [self.REQUIRED_MODEL])
        self.assertEqual(meta['requested_model'], self.REQUIRED_MODEL)
        self.assertEqual(meta['actual_model'], self.REQUIRED_MODEL)

    def test_b_clinical_assistant_tool_calling_uses_only_gemma_4_31b(self):
        seen_models = []

        def fake_urlopen(req, timeout=10):
            body = json.loads(req.data.decode('utf-8'))
            seen_models.append(body['model'])
            return _fake_http_response({
                'model': self.REQUIRED_MODEL,
                'choices': [{'message': {'content': 'Patient vital signs show stable hemodynamics with EWS 1.'}}],
            })

        with patch('urllib.request.urlopen', side_effect=fake_urlopen):
            res = ors.call_openrouter_with_tools(
                messages=[{'role': 'user', 'content': 'Summarize vitals'}],
                tools=[{'type': 'function', 'function': {'name': 'get_vitals', 'parameters': {'type': 'object', 'properties': {}}}}],
                model_override='nvidia/nemotron-3.5-super-vl:free',
            )

        self.assertTrue(res['success'])
        self.assertEqual(seen_models, [self.REQUIRED_MODEL])
        self.assertEqual(res['requested_model'], self.REQUIRED_MODEL)
        self.assertEqual(res['actual_model'], self.REQUIRED_MODEL)

    def test_c_rag_answer_generation_uses_only_gemma_4_31b(self):
        seen_models = []

        def fake_urlopen(req, timeout=15):
            body = json.loads(req.data.decode('utf-8'))
            seen_models.append(body['model'])
            return _fake_http_response({
                'model': self.REQUIRED_MODEL,
                'choices': [{'message': {'content': 'Per ICU-to-HDU transfer protocol, patients require EWS <= 3 and stable SpO2 for 6 hours.'}}],
            })

        with patch('urllib.request.urlopen', side_effect=fake_urlopen):
            ok, _, meta = ors.query_openrouter_gemini(
                'What are the ICU to HDU transfer criteria?',
                patient_context={'patient_id': 1, 'name': 'Rajesh Kumar', 'ews_score': 2},
                knowledge_context='Hospital Protocol: Transfer to HDU when EWS <= 3 and stable for 6 hours.',
                mode='patient',
            )

        self.assertTrue(ok)
        self.assertEqual(seen_models, [self.REQUIRED_MODEL])
        self.assertEqual(meta['actual_model'], self.REQUIRED_MODEL)

    def test_d_image_qa_uses_gemma_4_31b_and_never_switches_when_unsupported(self):
        img_path = _make_png_file()
        self.addCleanup(lambda: os.path.exists(img_path) and os.remove(img_path))
        seen_models = []

        def fake_urlopen(req, timeout=15):
            body = json.loads(req.data.decode('utf-8'))
            seen_models.append(body['model'])
            return _fake_http_response({
                'model': self.REQUIRED_MODEL,
                'choices': [{'message': {'content': '**Answer**\nTest image.\n\n**Visible observations**\nSolid color.\n\n**Limitations**\nLow resolution.\n\n**Important note**\nClinician review required.'}}],
            })

        with patch('urllib.request.urlopen', side_effect=fake_urlopen):
            res = vision_service.answer_image_question(
                image_source=img_path,
                user_question='What is shown?',
                image_scope='patient',
                base_dir=os.path.dirname(img_path),
            )

        self.assertTrue(res['success'])
        self.assertEqual(seen_models, [self.REQUIRED_MODEL])
        self.assertEqual(res['requested_model'], self.REQUIRED_MODEL)
        self.assertEqual(res['actual_model'], self.REQUIRED_MODEL)

        # If configured model does not support vision, fail clearly without switching models
        with patch.object(vision_service, 'verify_vision_provider_capability', return_value={
            'supports_image_input': False,
            'supports_tools_with_vision': False,
            'api_configured': True,
            'model': self.REQUIRED_MODEL,
        }):
            res_unsup = vision_service.answer_image_question(
                image_source=img_path,
                user_question='What is shown?',
                image_scope='patient',
                base_dir=os.path.dirname(img_path),
            )
        self.assertFalse(res_unsup['success'])
        self.assertEqual(res_unsup['failure_reason'], 'unsupported_model_modality')
        self.assertIsNone(res_unsup['actual_model'])

    def test_e_and_f_streaming_and_non_streaming_use_gemma_4_31b(self):
        seen_payloads = []

        def fake_urlopen(req, timeout=15):
            body = json.loads(req.data.decode('utf-8'))
            seen_payloads.append(body)
            return _fake_http_response({
                'model': self.REQUIRED_MODEL,
                'choices': [{'message': {'content': 'Ok'}}],
            })

        with patch('urllib.request.urlopen', side_effect=fake_urlopen):
            r_stream = ors._execute_openrouter_with_failover(
                payload={'model': 'nvidia/nemotron-3.5-super-vl:free', 'messages': [{'role': 'user', 'content': 'hi'}], 'stream': True},
                request_category='general_chat',
            )
            r_normal = ors._execute_openrouter_with_failover(
                payload={'model': 'google/gemma-4-26b-a4b-it:free', 'messages': [{'role': 'user', 'content': 'hi'}]},
                request_category='general_chat',
            )

        self.assertTrue(r_stream['success'])
        self.assertTrue(r_normal['success'])
        self.assertEqual([p['model'] for p in seen_payloads], [self.REQUIRED_MODEL, self.REQUIRED_MODEL])

    def test_g_fallback_prevention_on_all_error_types(self):
        scenarios = [
            ('429', urllib.error.HTTPError(ors.OPENROUTER_ENDPOINT, 429, 'Too Many Requests', {}, io.BytesIO(b'{"error":{"message":"rate limit"}}'))),
            ('404', urllib.error.HTTPError(ors.OPENROUTER_ENDPOINT, 404, 'Not Found', {}, io.BytesIO(b'{"error":{"message":"No endpoints found"}}'))),
            ('401', urllib.error.HTTPError(ors.OPENROUTER_ENDPOINT, 401, 'Unauthorized', {}, io.BytesIO(b'{"error":{"message":"Invalid API key"}}'))),
            ('503', urllib.error.HTTPError(ors.OPENROUTER_ENDPOINT, 503, 'Service Unavailable', {}, io.BytesIO(b'{"error":{"message":"Provider unavailable"}}'))),
            ('timeout', TimeoutError('Read timed out')),
            ('conn', ConnectionError('Connection refused')),
        ]
        for label, exc in scenarios:
            ors.reset_model_cooldowns()
            seen_models = []

            def fake_urlopen(req, timeout=15, _exc=exc):
                body = json.loads(req.data.decode('utf-8'))
                seen_models.append(body['model'])
                raise _exc

            with patch('urllib.request.urlopen', side_effect=fake_urlopen):
                res = ors._execute_openrouter_with_failover(
                    payload={'model': self.REQUIRED_MODEL, 'messages': [{'role': 'user', 'content': 'test'}]},
                    request_category='general_chat',
                )
            self.assertFalse(res['success'], f'Expected failure for {label}')
            self.assertEqual(seen_models, [self.REQUIRED_MODEL], f'Unexpected model switch on {label}: {seen_models}')
            self.assertEqual(res['attempted_models'], [self.REQUIRED_MODEL])
            self.assertIsNone(res['actual_model'])

    def test_h_environment_configuration_resolves_gemma_4_31b(self):
        self.assertEqual(ors.get_openrouter_model(), self.REQUIRED_MODEL)
        self.assertEqual(Config.OPENROUTER_MODEL, self.REQUIRED_MODEL)
        self.assertFalse(ors.is_model_fallback_enabled())
        self.assertEqual(ors.get_text_fallback_models(), [])
        self.assertEqual(ors.get_vision_fallback_models(), [])
        chain, _ = ors.build_candidate_model_chain(self.REQUIRED_MODEL, allow_model_fallback=True)
        self.assertEqual(chain, [self.REQUIRED_MODEL])

    def test_i_model_logging_records_configured_requested_and_actual_model(self):
        records = []

        class _ListHandler(logging.Handler):
            def emit(self, record):
                records.append(record.getMessage())

        handler = _ListHandler()
        prev_level = ors.logger.level
        ors.logger.setLevel(logging.INFO)
        ors.logger.addHandler(handler)
        self.addCleanup(lambda: (ors.logger.removeHandler(handler), ors.logger.setLevel(prev_level)))

        with patch('urllib.request.urlopen', return_value=_fake_http_response({
            'model': self.REQUIRED_MODEL,
            'choices': [{'message': {'content': 'Clinical answer.'}}],
        })):
            ors._execute_openrouter_with_failover(
                payload={'model': self.REQUIRED_MODEL, 'messages': [{'role': 'user', 'content': 'test'}]},
                request_category='general_chat',
            )

        success_logs = [m for m in records if 'OpenRouter request succeeded:' in m]
        self.assertTrue(success_logs)
        payload = json.loads(success_logs[-1].split('OpenRouter request succeeded:', 1)[1].strip())
        self.assertEqual(payload['configured_model'], self.REQUIRED_MODEL)
        self.assertEqual(payload['requested_model'], self.REQUIRED_MODEL)
        self.assertEqual(payload['actual_model'], self.REQUIRED_MODEL)
        self.assertEqual(payload['provider'], 'openrouter')
        self.assertEqual(payload['outcome'], 'success')
        self.assertNotIn('sk-or-test-primary-123456', success_logs[-1])

    def test_j_no_hardcoded_alternate_generative_model_overrides_in_runtime_code(self):
        backend_root = Path(__file__).resolve().parent.parent
        forbidden = (
            'nvidia/nemotron-3.5-super-vl',
            'nvidia/nemotron-3.5-lightning',
            'google/gemma-4-26b-a4b-it:free',
            'inclusionai/ling-3.2-flash:free',
            'particle-ai/particle-1:free',
            'baidu/ernie-5.5-flash-preview:free',
        )
        for py_path in backend_root.rglob('*.py'):
            if any(part in ('tests', '__pycache__', '.venv-rag') for part in py_path.parts):
                continue
            text = py_path.read_text(encoding='utf-8', errors='ignore')
            for bad in forbidden:
                self.assertNotIn(bad, text, f'Found forbidden fallback model {bad} in {py_path}')


if __name__ == '__main__':
    unittest.main()

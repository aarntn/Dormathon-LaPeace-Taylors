"""Agora Conversational AI: make the running agent speak, and describe our tools for it.

The agent itself is started by the team's Agora starter app (agora init --template nextjs).
Paste the output of GET /buckl/agent/tools into its join request (properties.llm.tools) and
set properties.advanced_features.enable_tools = true. Then POST the agent id to /buckl/agent.
"""
import os

import httpx

API = 'https://api.agora.io/api/conversational-ai-agent/v2/projects/{app_id}/agents/{agent_id}/speak'


class Speaker:
    def __init__(self, http=None):
        self.app_id = os.environ.get('AGORA_APP_ID', '')
        self.customer_id = os.environ.get('AGORA_CUSTOMER_ID', '')
        self.customer_secret = os.environ.get('AGORA_CUSTOMER_SECRET', '')
        self.agent_id = os.environ.get('AGORA_AGENT_ID', '')
        self.http = http or httpx.Client(timeout=5)
        self.last_error = ''

    @property
    def ready(self):
        return all((self.app_id, self.customer_id, self.customer_secret, self.agent_id))

    def speak(self, text: str, interrupt=True) -> bool:
        """Broadcast text through the agent's TTS. Never raises: the local alarm must not depend on this."""
        if not self.ready:
            self.last_error = 'Agora not configured (AGORA_APP_ID, AGORA_CUSTOMER_ID/SECRET, agent id)'
            return False
        body = {'text': text.encode()[:500].decode(errors='ignore'),  # API limit is 512 bytes
                'priority': 'INTERRUPT' if interrupt else 'APPEND', 'interruptable': True}
        try:
            response = self.http.post(API.format(app_id=self.app_id, agent_id=self.agent_id), json=body,
                                      auth=(self.customer_id, self.customer_secret))
            response.raise_for_status()
            self.last_error = ''
            return True
        except httpx.HTTPError as error:
            self.last_error = f'speak failed: {error}'
            return False


SYSTEM_PROMPT = (
    "You are BUCKL, a calm in-car co-pilot for drivers in Malaysia. Keep every reply to one or two short "
    "sentences. Never diagnose a medical or vehicle problem: say 'may' or 'possible'. Only give car advice that "
    "comes from the getCarCheck tool. If the driver says they are fine after an alert, call cancelAlert. "
    "Before a drive, ask four questions one at a time: hours slept, hours awake, how alert they feel "
    "(very alert, ok, a bit tired, very tired), and trip length (under 30 minutes, 30 to 60 minutes, 1 to 2 hours, "
    "over 2 hours), then call submitPredriveAnswers and read the result and plan aloud.")


def tools(base_url: str, token: str) -> list[dict]:
    """Custom tool declarations for properties.llm.tools (Agora custom tools format)."""
    base = base_url.rstrip('/') + '/buckl/tools'
    headers = {'X-BUCKL-Token': token}

    def tool(name, description, method='GET', properties=None, required=(), body=None):
        server = {'method': method, 'url': f'{base}/{name}', 'headers': headers, 'timeout_ms': 8000}
        if body is not None:
            server['body'] = body
        return {'type': 'function', 'function': {
            'name': name, 'description': description,
            'parameters': {'type': 'object', 'properties': properties or {}, 'required': list(required),
                           'additionalProperties': False}},
            'execution': {'mode': 'sync'}, 'server': server}

    return [
        tool('getDriverState', 'Current driver state from the eye camera: alert, tired, microsleep or lost, '
             'whether an alarm or emergency countdown is running, and recent harsh braking.'),
        tool('cancelAlert', 'Cancel the alarm and emergency countdown after the driver confirms they are OK.',
             method='POST', body={}),
        tool('startCarCheck', 'Take a photo of the dashboard warning light with the device camera and read it.',
             method='POST', body={}),
        tool('getCarCheck', 'Latest Car Check result: the possible problem, urgency and the advice to read out.'),
        tool('submitPredriveAnswers', 'Score readiness to drive from the four pre-drive answers.', method='POST',
             properties={
                 'slept': {'type': 'number', 'description': 'Hours slept last night'},
                 'awake': {'type': 'number', 'description': 'Hours awake so far today'},
                 'alert_self': {'type': 'string', 'enum': ['very_alert', 'ok', 'bit_tired', 'very_tired']},
                 'trip_length': {'type': 'string', 'enum': ['under_30', '30_60', '1_2h', 'over_2h']}},
             required=('slept', 'awake', 'alert_self', 'trip_length'),
             body={'slept': '{{args.slept}}', 'awake': '{{args.awake}}', 'alert_self': '{{args.alert_self}}',
                   'trip_length': '{{args.trip_length}}'}),
    ]

"""Agora Conversational AI for BUCKL, following the hackathon workshop setup.

Workshop (Part 4): the "device" in the Agora RTC channel is the laptop (mic + speaker); the agent runs
ASR -> LLM -> TTS in Agora Cloud. Handbook: use the Agora Agents SDK (Python: `pip install agora-agents`).

Flow
1. Dashboard "Start voice" -> POST /buckl/voice/start -> VoiceAgent.start():
   the SDK starts an agent in a new channel (tokens generated from App ID + App Certificate).
2. The dashboard joins the same channel with the Agora Web SDK (laptop mic + speaker).
3. BUCKL events call VoiceAgent.speak() -> session.say(..., priority=INTERRUPT) (the /speak API).
4. With BUCKL_PUBLIC_URL (HTTPS tunnel) set, the agent gets our custom tools (getDriverState, cancelAlert...).

LLM: BUCKL_LLM=agora (default, Agora-managed gpt-4o-mini, no vendor key) or bedrock
(Amazon Bedrock, needs AWS keys and BEDROCK_LLM_MODEL_ID).
"""
import os
import threading
import time

AGENT_UID = '1001'
USER_UID = 2002
GREETING = "Hi, I'm BUCKL. Before we drive: how many hours did you sleep last night?"


class VoiceAgent:
    def __init__(self):
        self.app_id = os.environ.get('AGORA_APP_ID', '')
        self.app_certificate = os.environ.get('AGORA_APP_CERTIFICATE', '')
        self.session = None
        self.channel = ''
        self.last_error = ''
        self._lock = threading.Lock()

    @property
    def configured(self):
        return bool(self.app_id and self.app_certificate)

    @property
    def ready(self):
        return self.session is not None

    @property
    def agent_id(self):
        return getattr(self.session, 'agent_id', '') if self.session else ''

    def _llm(self, tool_list):
        from agora_agent import AmazonBedrock, OpenAI
        system = [{'role': 'system', 'content': SYSTEM_PROMPT}]
        common = dict(system_messages=system, greeting_message=GREETING,
                      failure_message='Sorry, say that again?', max_history=30)
        if tool_list:
            common['tools'] = tool_list
        if os.environ.get('BUCKL_LLM', 'agora') == 'bedrock':
            return AmazonBedrock(access_key=os.environ['AWS_ACCESS_KEY_ID'],
                                 secret_key=os.environ['AWS_SECRET_ACCESS_KEY'],
                                 region=os.environ.get('AWS_REGION', 'ap-southeast-1'),
                                 model=os.environ['BEDROCK_LLM_MODEL_ID'], max_tokens=300, **common)
        # Agora-managed model: no vendor key needed (Agora Agents SDK README).
        return OpenAI(model=os.environ.get('BUCKL_AGORA_LLM_MODEL', 'gpt-4o-mini'), max_tokens=300, **common)

    def build_agent(self, tool_list=None):
        from agora_agent import Agent, Agora, Area, DeepgramSTT, MiniMaxTTS
        area = getattr(Area, os.environ.get('AGORA_AREA', 'AP'))
        client = Agora(area=area, app_id=self.app_id, app_certificate=self.app_certificate)
        agent = Agent(client=client, turn_detection={'language': 'en-US'}) \
            .with_stt(DeepgramSTT(model='nova-3', language='en')) \
            .with_llm(self._llm(tool_list)) \
            .with_tts(MiniMaxTTS(model='speech_2_6_turbo', voice_id='English_captivating_female1'))
        return agent.with_tools(True) if tool_list else agent

    def start(self, tool_list=None) -> dict:
        """Start the agent and return what the browser needs to join the channel."""
        from agora_agent import expires_in_hours, generate_client_token
        if not self.configured:
            raise RuntimeError('Set AGORA_APP_ID and AGORA_APP_CERTIFICATE (Agora Console)')
        with self._lock:
            self.stop()
            agent = self.build_agent(tool_list)
            self.channel = f'buckl-{int(time.time())}'
            session = agent.create_session(channel=self.channel, agent_uid=AGENT_UID, remote_uids=[str(USER_UID)],
                                           name=self.channel, idle_timeout=60, expires_in=expires_in_hours(2))
            session.start()
            self.session = session
            self.last_error = ''
            token = generate_client_token(self.app_id, self.app_certificate, self.channel, USER_UID,
                                          token_expire=7200)
            return {'app_id': self.app_id, 'channel': self.channel, 'uid': USER_UID, 'token': token,
                    'agent_id': self.agent_id, 'tools': bool(tool_list)}

    def stop(self):
        if self.session is not None:
            try:
                self.session.stop()   # leave: stops billing minutes
            except Exception as error:
                self.last_error = f'stop failed: {error}'
            self.session = None

    def speak(self, text: str, interrupt=True) -> bool:
        """Agent says text now. Never raises: the local alarm must not depend on this."""
        if self.session is None:
            self.last_error = 'Voice not started (press Start voice on the dashboard)'
            return False
        try:
            self.session.say(text.encode()[:500].decode(errors='ignore'),  # /speak limit 512 bytes
                             priority='INTERRUPT' if interrupt else 'APPEND', interruptable=True)
            self.last_error = ''
            return True
        except Exception as error:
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

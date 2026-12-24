"""OpenHands SDK。使い方: python oh_driver.py <port> <dir> <window>"""
import sys, time
from openhands.sdk import LLM, Agent, Conversation, Tool
from openhands.sdk.context.condenser import LLMSummarizingCondenser
from openhands.tools.file_editor import FileEditorTool
port, work, window = sys.argv[1:4]
from openhands.tools.preset.default import get_default_tools
TOOLS = get_default_tools(enable_browser=False)
mk = lambda u: LLM(model="openai/mock", base_url=f"http://127.0.0.1:{port}/v1", api_key="x", usage_id=u, max_input_tokens=int(window), max_output_tokens=4096)
agent = Agent(llm=mk("agent"), tools=TOOLS, condenser=LLMSummarizingCondenser(llm=mk("condenser")))
c = Conversation(agent=agent, workspace=work, visualizer=None)
pad = int(sys.argv[4]) if len(sys.argv) > 4 else 0
c.send_message("Read all the input files, then write result.txt." + " Follow the project rules carefully."[:] * (pad // 36))
try: c.run()
except Exception as e: print("ERR", repr(e)[:600])
print("STATUS", c.state.execution_status, flush=True)
from collections import Counter
print("EVENTS", dict(Counter(type(e).__name__ for e in c.state.events)))
for e in list(c.state.events)[-2:]: print("LAST", type(e).__name__, str(e)[:400])

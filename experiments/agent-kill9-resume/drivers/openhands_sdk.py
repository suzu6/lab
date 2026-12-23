"""OpenHands SDK (同一プロセス)。使い方: python openhands_sdk.py <port> <dir> <start|open|resume|message|agent-json>"""
import os, sys, time, uuid
from openhands.sdk import LLM, Agent, Conversation, Tool
from openhands.tools.preset.default import get_default_condenser
from openhands.tools.terminal import TerminalTool

port, work, mode = sys.argv[1:4]
llm = LLM(model="openai/mock", base_url=f"http://127.0.0.1:{port}/v1", api_key="x", usage_id="mock", max_input_tokens=int(os.environ["WINDOW"]))
agent = Agent(llm=llm, tools=[Tool(name=TerminalTool.name)],
              condenser=get_default_condenser(llm.model_copy(update={"usage_id": "condenser"})))
if mode == "agent-json":
    print(agent.model_dump_json(context={"expose_secrets": True}))
    sys.exit()
conversation = Conversation(agent=agent, workspace=work, persistence_dir=f"{work}/state",
                            conversation_id=uuid.UUID(int=1), visualizer=None,
                            max_iteration_per_run=100_000, stuck_detection=False)
print("open", conversation.state.execution_status, flush=True)
if mode == "open":
    time.sleep(60)
if mode in ("start", "message"):
    conversation.send_message(os.environ["GOAL"] if mode == "start" else "continue")
conversation.run()
print("done", conversation.state.execution_status, flush=True)

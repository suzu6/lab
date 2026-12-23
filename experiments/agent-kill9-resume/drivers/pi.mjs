// pi (SDK)。使い方: node pi.mjs <port> <dir> <start|open|resume|message>
import { mkdirSync, writeFileSync } from 'node:fs'
import { createAgentSession, SessionManager, ModelRuntime } from '@earendil-works/pi-coding-agent'

const [port, dir, mode] = process.argv.slice(2)
const real = process.env.REAL_MODEL // 本物のモデル。接続先だけ中継に向け、認証は AUTH_HOME のログイン情報を使う
const modelsPath = `${process.env.HOME}/.pi/agent/models.json`
mkdirSync(`${process.env.HOME}/.pi/agent`, { recursive: true })
writeFileSync(modelsPath, JSON.stringify({ providers: real
  ? { anthropic: { baseUrl: `http://127.0.0.1:${port}` } }
  : { mock: { baseUrl: `http://127.0.0.1:${port}/v1`, api: 'openai-completions', apiKey: 'x', models: [{ id: 'mock', contextWindow: Number(process.env.WINDOW), maxTokens: 4096 }] } } }))
const modelRuntime = await ModelRuntime.create(real ? { authPath: `${process.env.AUTH_HOME}/.pi/agent/auth.json`, modelsPath } : {})
const model = real ? modelRuntime.getModel('anthropic', real) : modelRuntime.getModel('mock', 'mock')
const sessions = `${dir}/sessions`
const { session } = await createAgentSession({
  cwd: dir, modelRuntime, model,
  sessionManager: mode === 'start' ? SessionManager.create(dir, sessions) : SessionManager.continueRecent(dir, sessions),
})
console.log('open', session.messages.map(message => message.role).join(','))
if (mode === 'start') await session.prompt(process.env.GOAL)
if (mode === 'message') await session.prompt('continue')
if (mode === 'resume') await session.agent.continue()
if (mode === 'open') await new Promise(resolve => setTimeout(resolve, 60_000))
console.log('done')
process.exit(0)

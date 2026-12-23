// pi (SDK)。使い方: node pi.mjs <port> <dir> <start|open|resume|message>
import { mkdirSync, writeFileSync } from 'node:fs'
import { createAgentSession, SessionManager, ModelRuntime } from '@earendil-works/pi-coding-agent'

const [port, dir, mode] = process.argv.slice(2)
mkdirSync(`${process.env.HOME}/.pi/agent`, { recursive: true })
writeFileSync(`${process.env.HOME}/.pi/agent/models.json`, JSON.stringify({ providers: { mock: { baseUrl: `http://127.0.0.1:${port}/v1`, api: 'openai-completions', apiKey: 'x', models: [{ id: 'mock', contextWindow: Number(process.env.WINDOW), maxTokens: 4096 }] } } }))
const modelRuntime = await ModelRuntime.create()
const sessions = `${dir}/sessions`
const { session } = await createAgentSession({
  cwd: dir, modelRuntime, model: modelRuntime.getModel('mock', 'mock'),
  sessionManager: mode === 'start' ? SessionManager.create(dir, sessions) : SessionManager.continueRecent(dir, sessions),
})
console.log('open', session.messages.map(message => message.role).join(','))
if (mode === 'start') await session.prompt(process.env.GOAL)
if (mode === 'message') await session.prompt('continue')
if (mode === 'resume') await session.agent.continue()
if (mode === 'open') await new Promise(resolve => setTimeout(resolve, 60_000))
console.log('done')
process.exit(0)

// pi-durable。使い方: node pi-durable.mjs <port> <dir> <start|open|resume|message>
import { writeFileSync } from 'node:fs'
import { BACKGROUND_CONTEXT as context } from '@earendil-works/chord/context'
import { createModels, createProvider, envApiKeyAuth } from '@earendil-works/pi-ai'
import { openAICompletionsApi } from '@earendil-works/pi-ai/api/openai-completions.lazy'
import { createRegistry, Harness } from '@earendil-works/pi-durable'
import { NodeExecutionEnv } from '@earendil-works/pi-durable/env/node'
import { openNodeSqliteStorage } from '@earendil-works/pi-durable/storage/sqlite/node'
import { CodingTools } from '@earendil-works/pi-durable/tools'

const [port, dir, mode] = process.argv.slice(2)
const baseUrl = `http://127.0.0.1:${port}/v1`
const real = process.env.REAL_MODEL // 本物のモデル。pi と同じログイン情報を使い、接続先だけ中継に向ける
let models = createModels()
if (real) {
  const { ModelRuntime } = await import('@earendil-works/pi-coding-agent')
  writeFileSync(`${dir}/models.json`, JSON.stringify({ providers: { anthropic: { baseUrl: `http://127.0.0.1:${port}` } } }))
  models = await ModelRuntime.create({ authPath: `${process.env.AUTH_HOME}/.pi/agent/auth.json`, modelsPath: `${dir}/models.json` })
} else {
  models.setProvider(createProvider({
    id: 'mock', name: 'mock', baseUrl, auth: { apiKey: envApiKeyAuth('mock', ['MOCK_KEY']) }, api: openAICompletionsApi(),
    models: [{ id: 'mock', name: 'mock', api: 'openai-completions', provider: 'mock', baseUrl, reasoning: false, input: ['text'], cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 }, contextWindow: Number(process.env.WINDOW), maxTokens: 4096 }],
  }))
}
const registry = createRegistry()
registry.install(CodingTools)
const harness = await Harness.open(await openNodeSqliteStorage(`${dir}/session.sqlite`), {
  models, registry, env: () => new NodeExecutionEnv({ cwd: dir }), onReport: report => console.log('report', report.kind, String(report.error)),
}, context)
const root = await harness.root(context, { agent: { model: real ? { provider: 'anthropic', modelId: real } : { provider: 'mock', modelId: 'mock' } } })
console.log('open')
if (mode === 'start') await (await root.submit({ type: 'input', content: process.env.GOAL }, context)).wait(context)
if (mode === 'message') await (await root.submit({ type: 'input', content: 'continue' }, context)).wait(context)
if (mode === 'resume') { harness.resume(); await root.waitForIdle(context) }
if (mode === 'open') await new Promise(resolve => setTimeout(resolve, 60_000))
console.log('done')
await harness.close(context)

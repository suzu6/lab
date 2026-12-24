// Anthropic Messages API への中継。模擬LLMの代わりに置き、本物のモデルへ要求を送りながら mock-llm.mjs と同じ形の記録を残す。
// 認証ヘッダーはそのまま転送し、記録しない。MODEL があればモデル名を書き換え、転送した要求が MAX_REQUESTS を超えたら 429 を返す。
// 使い方: MODEL=claude-haiku-5-5 node relay-llm.mjs <port> <出力先> <llm|tool|after>
import { appendFileSync } from 'node:fs'
import { createServer } from 'node:http'

const [port, dir, scene] = process.argv.slice(2)
const UPSTREAM = process.env.UPSTREAM ?? 'https://api.anthropic.com'
const MODEL = process.env.MODEL
const MAX_REQUESTS = Number(process.env.MAX_REQUESTS ?? 30)
const HOLD = 6000 // kill する間、転送を止めておく時間 (ms)。止めている要求は上流へ送らない
const SKIP = new Set(['host', 'content-length', 'connection', 'accept-encoding', 'transfer-encoding', 'content-encoding'])
let main = 0
let forwarded = 0
let held = false
const log = entry => appendFileSync(`${dir}/llm.jsonl`, JSON.stringify({ t: Date.now(), ...entry }) + '\n')
const blocks = content => (typeof content === 'string' ? [{ type: 'text', text: content }] : content ?? [])
const plain = content => blocks(content).map(block => block.text ?? '').join('')

// 応答 (SSE または JSON) から、停止理由、文章、ツール呼び出しの引数、使用量を取り出す
const digest = (raw, stream) => {
  const out = { stop: null, model: null, text: '', calls: [], usage: {} }
  if (!stream) {
    const body = JSON.parse(raw)
    out.stop = body.stop_reason
    out.model = body.model
    out.usage = body.usage ?? {}
    for (const block of body.content ?? []) {
      if (block.type === 'text') out.text += block.text
      if (block.type === 'tool_use') out.calls.push({ name: block.name, input: block.input })
    }
    return out
  }
  const partial = {}
  for (const line of raw.split('\n')) {
    if (!line.startsWith('data: ')) continue
    const event = JSON.parse(line.slice(6))
    if (event.type === 'message_start') Object.assign(out, { model: event.message.model, usage: { ...event.message.usage } })
    if (event.type === 'content_block_start' && event.content_block.type === 'tool_use') partial[event.index] = { name: event.content_block.name, json: '' }
    if (event.type === 'content_block_delta' && event.delta.type === 'text_delta') out.text += event.delta.text
    if (event.type === 'content_block_delta' && event.delta.type === 'input_json_delta') partial[event.index].json += event.delta.partial_json
    if (event.type === 'message_delta') {
      out.stop = event.delta.stop_reason ?? out.stop
      Object.assign(out.usage, event.usage ?? {})
    }
  }
  out.calls = Object.values(partial).map(call => ({ name: call.name, input: JSON.parse(call.json || '{}') }))
  return out
}

createServer((req, res) => {
  const chunks = []
  req.on('data', chunk => chunks.push(chunk))
  req.on('end', async () => {
    const headers = Object.fromEntries(Object.entries(req.headers).filter(([name]) => !SKIP.has(name)))
    let body = Buffer.concat(chunks)
    const messages = req.method === 'POST' && /\/v1\/messages(\?|$)/.test(req.url)
    let n = 0
    let input
    if (messages) {
      input = JSON.parse(body)
      const shell = (input.tools ?? []).some(tool => /(^|__)(bash|shell|terminal)$/i.test(tool.name))
      n = shell ? ++main : 0 // 0 はタイトル生成などの補助要求
      const results = input.messages.flatMap(message => blocks(message.content)).filter(block => block.type === 'tool_result').map(block => plain(block.content))
      log({ event: 'request', n, roles: input.messages.map(message => message.role), results, model: input.model })
      if (shell && !held && ((scene === 'llm' && n === 1) || (scene === 'after' && results.length))) {
        held = true
        log({ event: 'hold', n })
        await new Promise(resolve => setTimeout(resolve, HOLD))
      }
      if (res.destroyed) return log({ event: 'client-gone', n })
      if (++forwarded > MAX_REQUESTS) {
        log({ event: 'capped', n })
        res.writeHead(429, { 'content-type': 'application/json' })
        return res.end(JSON.stringify({ type: 'error', error: { type: 'rate_limit_error', message: 'relay request cap reached' } }))
      }
      if (MODEL) {
        input.model = MODEL
        body = Buffer.from(JSON.stringify(input))
      }
    }
    const abort = new AbortController()
    res.on('close', () => abort.abort())
    try {
      const upstream = await fetch(UPSTREAM + req.url, { method: req.method, headers, body: ['GET', 'HEAD'].includes(req.method) ? undefined : body, signal: abort.signal })
      res.writeHead(upstream.status, Object.fromEntries([...upstream.headers].filter(([name]) => !SKIP.has(name))))
      let raw = ''
      const decoder = new TextDecoder()
      for await (const chunk of upstream.body ?? []) {
        res.write(chunk)
        raw += decoder.decode(chunk, { stream: true })
      }
      res.end()
      if (!messages) return
      if (!upstream.ok) return log({ event: 'upstream-error', n, status: upstream.status, body: raw.slice(0, 300) })
      const reply = digest(raw, input.stream)
      log({ event: 'reply', n, final: Boolean(n && reply.stop !== 'tool_use'), ...reply })
    } catch (error) {
      log({ event: abort.signal.aborted ? 'client-gone' : 'relay-error', n, error: String(error) })
      res.destroy()
    }
  })
}).listen(Number(port), '127.0.0.1')

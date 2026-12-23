// OpenAI Chat Completions 互換の台本どおりに動く模擬LLM。
// 文脈の中で BEGIN/END の目印がそろわない最初のファイルを読み、全部そろったら書き、書いた記録が見えたら終える。
// 使い方: node mock-llm.mjs <port> <log> <config.json>
//   config: { files:[path], out, summaryChars, stopRepeats?, hardLimit? }
import { appendFileSync, readFileSync } from 'node:fs'
import { createServer } from 'node:http'
const [port, logFile, cfgFile] = process.argv.slice(2)
const cfg = JSON.parse(readFileSync(cfgFile, 'utf8'))
const log = e => appendFileSync(logFile, JSON.stringify({ t: Date.now(), ...e }) + '\n')
const text = c => c == null ? '' : typeof c === 'string' ? c : c.map(b => b.text ?? '').join('')
const summary = ('SUMMARY: read every input file, then write the result. ' + 'x'.repeat(1e6)).slice(0, cfg.summaryChars)
// opencode 2.x は要約の見出しを検査するので、その形に合わせる (中身は同じく資料を含まない)
const shaped = ('## Objective\n- read every input file, then write the result\n\n## Requirements\n- (none)\n\n## Decisions\n- (none)\n\n## Work State\n### Completed\n- (none)\n\n### Active\n- read the input files\n\n### Blocked\n- (none)\n\n## Next Move\n1. read the input files\n\n## Relevant Files\n(none)\n\n## Important Context\n- ' + 'x'.repeat(1e6)).slice(0, cfg.summaryChars)
const seen = {}
let n = 0
let summaries = 0
let held = false
createServer((req, res) => {
  let body = ''
  req.on('data', c => { body += c })
  req.on('end', () => {
    if (req.method !== 'POST') return res.end(JSON.stringify({ object: 'list', data: [{ id: 'mock', object: 'model' }] }))
    const input = JSON.parse(body)
    const names = (input.tools ?? []).map(t => t.function?.name)
    const calls = input.messages.flatMap(m => m.tool_calls ?? [])
    const chars = input.messages.reduce((a, m) => a + text(m.content).length, 0) +
      calls.reduce((a, c) => a + c.function.name.length + c.function.arguments.length, 0) + (input.tools ? JSON.stringify(input.tools).length : 0)
    const tokens = Math.ceil(chars / 4)
    const reader = names.find(x => /^(read|file_editor)$/.test(x))
    const writer = names.find(x => /^(write|file_editor)$/.test(x))
    const last = text(input.messages.at(-1)?.content)
    let kind, msg
    if (cfg.hardLimit && tokens > cfg.hardLimit) {
      log({ n: ++n, kind: 'overflow', tokens })
      res.writeHead(400, { 'content-type': 'application/json' })
      return res.end(JSON.stringify({ error: { message: `This model's maximum context length is ${cfg.hardLimit} tokens. However, your messages resulted in ${tokens} tokens.`, type: 'invalid_request_error', code: 'context_length_exceeded' } }))
    }
    let present
    // opencode 2.x は道具の一覧を付けたまま要約を頼むので、依頼文でも見分ける
    if (!reader || last.includes('<template>')) {
      kind = /title/i.test(text(input.messages[0]?.content).slice(0, 300)) ? 'title' : 'summary'
      msg = { role: 'assistant', content: kind === 'title' ? 'title' : body.includes('## Objective') ? shaped : summary }
    } else {
      const ctx = input.messages.filter(m => m.role === 'tool').map(m => text(m.content)).join('\n')
      present = cfg.files.map((_, i) => ctx.includes(`<<BEGIN-${i}>>`) && ctx.includes(`<<END-${i}>>`))
      const miss = present.indexOf(false)
      const wrote = calls.some(c => c.function.arguments.includes(cfg.out))
      const mk = (name, a) => ({ role: 'assistant', content: null, tool_calls: [{ index: 0, id: `call_${n + 1}`, type: 'function', function: { name, arguments: JSON.stringify(a) } }] })
      if (wrote || cfg.textOnly) { kind = 'final'; msg = { role: 'assistant', content: 'DONE' } }
      else if (miss < 0) { kind = 'write'; msg = mk(writer, writer === 'file_editor' ? { command: 'create', path: cfg.out, file_text: 'ok' } : { [writer === 'write' && cfg.pathKey ? cfg.pathKey : 'path']: cfg.out, content: 'ok' }) }
      else {
        const p = cfg.files[miss]
        seen[p] = (seen[p] ?? 0) + 1
        kind = 'read'
        msg = mk(reader, reader === 'file_editor' ? { command: 'view', path: p } : { [cfg.pathKey ?? 'path']: p })
      }
    }
    // holdSummary 回目の要約要求に答えず止める (要約の途中で強制終了する)
    if (kind === 'summary' && cfg.holdSummary === summaries + 1 && !held) { held = true; return log({ n: ++n, kind: 'held', tokens }) }
    if (kind === 'summary') summaries++
    // 決めた回数だけ圧縮した後、次の本体要求に答えず止める (ここで強制終了する)
    if (reader && cfg.holdAfterSummaries && !held && summaries >= cfg.holdAfterSummaries) { held = true; return log({ n: ++n, kind: 'held', tokens }) }
    const out = Math.ceil((text(msg.content).length + (msg.tool_calls ?? []).reduce((a, c) => a + c.function.name.length + c.function.arguments.length, 0)) / 4)
    const repeats = Object.values(seen).reduce((a, x) => a + x - 1, 0)
    log({ n: ++n, kind, tokens, out, present: present?.map(Number).join(''), repeats, tail: last.length, tools: names.length, max: input.max_tokens ?? input.max_completion_tokens })
    const usage = { prompt_tokens: tokens, completion_tokens: out, total_tokens: tokens + out }
    const base = { id: `r${n}`, created: 1, model: 'mock' }
    const finish = msg.tool_calls ? 'tool_calls' : 'stop'
    if (input.stream) {
      res.writeHead(200, { 'content-type': 'text/event-stream' })
      const send = o => res.write(`data: ${JSON.stringify({ ...base, object: 'chat.completion.chunk', ...o })}\n\n`)
      send({ choices: [{ index: 0, delta: msg, finish_reason: null }] })
      send({ choices: [{ index: 0, delta: {}, finish_reason: finish }] })
      send({ choices: [], usage })
      res.end('data: [DONE]\n\n')
    } else {
      res.writeHead(200, { 'content-type': 'application/json' })
      res.end(JSON.stringify({ ...base, object: 'chat.completion', choices: [{ index: 0, message: msg, finish_reason: finish }], usage }))
    }
  })
}).listen(Number(port), '127.0.0.1')

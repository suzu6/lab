// OpenAI Chat Completions 互換の模擬LLM。1回目はシェル実行を頼み、結果を受け取ったら FINISHED と答える。
// long では、文脈に見えている最後の結果 (RESULT_<番号>) の次の番号を頼み、<手数> 回で終える。要約の依頼には最後の番号だけを返す。
// 使い方: node mock-llm.mjs <port> <出力先> <llm|tool|after|long|compacting|compacted> [手数] [1手の文字数]
// compacting は最初の要約の応答を、compacted は要約後の最初の応答を止める。ほかは long と同じ
import { appendFileSync } from 'node:fs'
import { createServer } from 'node:http'

const [port, dir, scene, steps, chars = 4000] = process.argv.slice(2)
const long = /^(long|compact)/.test(scene)
const HOLD = 6000 // kill する間、応答を止めておく時間 (ms)
const command = `echo start >> ${dir}/effect.log; sleep ${scene === 'tool' ? 5 : 0.1}; echo end >> ${dir}/effect.log; echo RESULT_OK`
// 1手で約4,000文字を出力する。命令文には RESULT_<番号> の形を残さない
const stepCommand = i => `echo start ${i} >> ${dir}/effect.log; sleep ${scene === 'long' ? 0.3 : 0.05}; echo end ${i} >> ${dir}/effect.log; echo RESULT"_"${i}; yes ${'x'.repeat(99)} | head -n ${chars / 100}; echo RESULT"_"${i}`
// 依頼文に見出しのひな形があれば、同じ見出しで返す (OpenCode は見出しがそろわない要約を受け付けない)
const summary = (content, last) => {
  const text = typeof content === 'string' ? content : content.map(part => part.text ?? '').join('\n')
  return [...new Set(text.match(/^#{2,3} .+$/gm) ?? ['## Summary'])].map(heading => `${heading}\n- RESULT_${last}\n`).join('\n')
}
let main = 0
let held = false
let previous = 0 // 直前の作業要求の大きさ。2割以上縮んだら要約後とみなす
const log = entry => appendFileSync(`${dir}/llm.jsonl`, JSON.stringify({ t: Date.now(), ...entry }) + '\n')

createServer((req, res) => {
  let body = ''
  req.on('data', chunk => { body += chunk })
  req.on('end', async () => {
    if (req.method !== 'POST') return res.end(JSON.stringify({ object: 'list', data: [{ id: 'mock', object: 'model' }] }))
    const input = JSON.parse(body)
    const names = (input.tools ?? []).map(tool => tool.function?.name)
    const text = JSON.stringify(input.messages)
    const tail = JSON.stringify(input.messages.at(-1))
    // OpenCode は要約の依頼にもツール定義を付けるので、最後の指示の文面でも見分ける
    const tools = names.find(name => /^(bash|shell|terminal)$/.test(name))
    const compaction = long && (tools ? /only the structured summary|required summary template/.test(tail) : /summar/i.test(text))
    const shell = compaction ? undefined : tools
    const results = input.messages.filter(message => message.role === 'tool').map(message => message.content)
    const n = shell ? ++main : 0 // 0 はタイトル生成などの補助要求
    const tokens = Math.ceil((text.length + JSON.stringify(input.tools ?? []).length) / 4) // 1トークン=4文字とみなす
    const last = Math.max(0, ...[...text.matchAll(/RESULT_(\d+)/g)].map(match => Number(match[1])))
    log(long
      ? { event: 'request', n, tokens, last, messages: input.messages.length, goal: text.includes('GOAL_MARKER'), kind: shell ? 'work' : compaction ? 'compaction' : 'other', head: shell ? undefined : tail.slice(0, 160) }
      : { event: 'request', n, roles: input.messages.map(message => message.role), results })
    if (process.env.HARD_LIMIT && tokens > Number(process.env.HARD_LIMIT)) {
      log({ event: 'overflow', n, tokens })
      res.writeHead(400, { 'content-type': 'application/json' })
      const message = `This model's maximum context length is ${process.env.HARD_LIMIT} tokens. However, your messages resulted in ${tokens} tokens.`
      return res.end(JSON.stringify({ error: { message, type: 'invalid_request_error', code: 'context_length_exceeded' } }))
    }
    if (process.env.DUMP) appendFileSync(`${dir}/dump.jsonl`, text + '\n')
    const shrunk = shell && tokens < previous * 0.8
    if (shell) previous = tokens
    if (!held && ((scene === 'compacting' && compaction) || (scene === 'compacted' && shrunk))) {
      held = true
      log({ event: 'hold', n })
      await new Promise(resolve => setTimeout(resolve, HOLD))
    }
    if (shell && !held && ((scene === 'llm' && n === 1) || (scene === 'after' && results.length))) {
      held = true
      await new Promise(resolve => setTimeout(resolve, HOLD))
    }
    if (res.destroyed) return log({ event: 'client-gone', n })
    const call = shell && (long ? last < Number(steps) : !results.length)
    const message = call
      ? { role: 'assistant', content: null, tool_calls: [{ index: 0, id: `call_${n}`, type: 'function', function: { name: shell, arguments: JSON.stringify({ command: long ? stepCommand(last + 1) : command, ...(shell === 'shell' ? { description: 'run' } : {}) }) } }] }
      : { role: 'assistant', content: shell ? 'FINISHED' : long ? summary(input.messages.at(-1).content, last) : 'title' }
    const finish = call ? 'tool_calls' : 'stop'
    const base = { id: `r${n}`, created: 1, model: 'mock' }
    const usage = { prompt_tokens: tokens, completion_tokens: 50, total_tokens: tokens + 50 }
    if (input.stream) {
      res.writeHead(200, { 'content-type': 'text/event-stream' })
      const send = (delta, reason) => res.write(`data: ${JSON.stringify({ ...base, object: 'chat.completion.chunk', choices: [{ index: 0, delta, finish_reason: reason }] })}\n\n`)
      send(message, null)
      send({}, finish)
      res.write(`data: ${JSON.stringify({ ...base, object: 'chat.completion.chunk', choices: [], usage })}\n\n`)
      res.end('data: [DONE]\n\n')
    } else {
      res.writeHead(200, { 'content-type': 'application/json' })
      res.end(JSON.stringify({ ...base, object: 'chat.completion', choices: [{ index: 0, message, finish_reason: finish }], usage }))
    }
    log({ event: 'reply', n, final: Boolean(shell && !call) })
  })
}).listen(Number(port), '127.0.0.1')

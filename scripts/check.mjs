import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs'
import { resolve, sep } from 'node:path'
import { load, JSON_SCHEMA } from 'js-yaml'
import MarkdownIt from 'markdown-it'

const markdown = new MarkdownIt()
for (const file of readdirSync('articles').filter(name => name.endsWith('.md'))) {
  const slug = file.slice(0, -3)
  const fail = message => { throw new Error(file + ' — ' + message) }
  if (!/^[a-z0-9_-]{12,50}$/.test(slug)) fail('Invalid slug')
  const source = readFileSync('articles/' + file, 'utf8').replaceAll('\r\n', '\n')
  const header = source.match(/^---\n([\s\S]*?)\n---(?:\n|$)/)
  if (!header) fail('Missing front matter')
  const meta = load(header[1], { schema: JSON_SCHEMA })
  if (typeof meta?.published !== 'boolean' || !['tech', 'idea'].includes(meta.type)
    || typeof meta.title !== 'string' || !Array.isArray(meta.topics)) fail('Invalid front matter')
  if (meta.published && !meta.title.trim()) fail('Missing title')

  const dir = 'experiments/' + slug
  const links = []
  const tokens = markdown.parse(source.slice(header[0].length), {})
  for (const token of tokens.flatMap(block => block.children ?? [])) {
    if (token.type === 'link_open') links.push(token.attrGet('href'))
    if (token.type !== 'image') continue
    const src = token.attrGet('src')
    if (/^https?:\/\//i.test(src)) continue
    const path = resolve('.' + decodeURIComponent(src.split(/[?#]/)[0]))
    if (!src.startsWith('/images/') || !path.startsWith(resolve('images') + sep)
      || !existsSync(path) || !statSync(path).isFile()) fail('Missing or invalid image ' + src)
    if (statSync(path).size > 3_000_000) fail('Image exceeds 3 MB ' + src)
  }
  const url = 'https://github.com/suzu6/lab/tree/main/' + dir
  const linked = links.some(href => href === url || href.startsWith(url + '/'))
  if (linked && !existsSync(dir)) fail('Missing ' + dir)
  if (meta.published && existsSync(dir) && !linked) fail('Link required ' + url)
}

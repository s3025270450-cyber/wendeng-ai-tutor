import MarkdownIt from 'markdown-it'
import { katex } from '@mdit/plugin-katex'
import 'katex/dist/katex.min.css'
import 'katex/contrib/mhchem'

const md = new MarkdownIt({ html: false, breaks: true }).use(katex, {
  throwOnError: false,
  trust: false,
  maxExpand: 600,
})
md.disable(['image', 'link', 'autolink'])
export const render = (s: string) => md.render(s)

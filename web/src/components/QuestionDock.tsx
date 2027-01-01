import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { ArrowUpRight, FileText, Mic, Plus, Square, X } from 'lucide-react'
import { docFrom, type Doc } from '../store'

interface SpeechSession {
  lang: string
  onresult: (e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void
  onerror: (e: { error: string }) => void
  onend: () => void
  start: () => void
  stop: () => void
  abort: () => void
}
type SpeechConstructor = new () => SpeechSession
const browser = window as Window & {
  SpeechRecognition?: SpeechConstructor
  webkitSpeechRecognition?: SpeechConstructor
}
const Speech = browser.SpeechRecognition || browser.webkitSpeechRecognition

type Props = {
  text: string
  edit: (q: string) => void
  files: Doc[]
  changeFiles: (files: Doc[]) => void
  submit: () => void
  busy: boolean
}
export default function QuestionDock({ text, edit, files, changeFiles, submit, busy }: Props) {
  const field = useRef<HTMLTextAreaElement>(null)
  const input = useRef<HTMLInputElement>(null)
  const speech = useRef<SpeechSession | null>(null)
  const [prompt, confirmVoice] = useState(false)
  const [listening, listen] = useState(false)
  const [error, report] = useState('')
  const [reading, setReading] = useState(false)
  const [expanded, expand] = useState('')
  const [tall, setTall] = useState(false)
  const readId = useRef(0)
  const hasText = !!text.trim()
  const locked = busy || reading
  const focus = () => field.current?.focus({ preventScroll: true })
  useLayoutEffect(() => {
    const el = field.current!
    function fit() {
      el.style.height = 'auto'
      // The vertical inset sits outside the scrolling text, so the top line stays whole.
      const height = el.value ? el.scrollHeight + el.offsetHeight - el.clientHeight : 30
      el.style.height = Math.max(30, Math.min(height, 66)) + 'px'
      setTall(height > 66)
    }
    fit()
    window.addEventListener('resize', fit)
    return () => window.removeEventListener('resize', fit)
  }, [text])
  useEffect(
    () => () => {
      readId.current++
      const s = speech.current
      speech.current = null
      s?.abort()
    },
    [],
  )
  async function attach(picked: File[]) {
    if (!picked.length) return
    const id = ++readId.current
    report('')
    setReading(true)
    const next = [...files],
      failures: string[] = []
    for (const f of picked) {
      if (id !== readId.current) return
      try {
        const doc = await docFrom(f, false)
        if (next.some((x) => x.title === doc.title && x.chunks.join('\n') === doc.chunks.join('\n'))) continue
        next.push(doc)
      } catch {
        failures.push(f.name)
      }
    }
    if (id !== readId.current) return
    changeFiles(next)
    if (failures.length)
      report('无法添加 ' + failures.join('、') + '。请选择 UTF-8 编码、非空且不超过 128 KiB 的 TXT 或 MD。')
    setReading(false)
    focus()
  }
  function mic() {
    report('')
    if (speech.current) {
      speech.current.stop()
      return
    }
    if (!Speech) {
      report('当前浏览器不支持语音识别，可用系统听写或键盘输入。')
      focus()
      return
    }
    confirmVoice(!prompt)
  }
  function dictate() {
    if (!Speech || speech.current) return
    confirmVoice(false)
    try {
      const session = new Speech()
      speech.current = session
      session.lang = 'zh-CN'
      session.onresult = (e) => {
        if (speech.current !== session) return
        const words = Array.from(e.results, (r) => r[0]?.transcript || '')
          .join('')
          .trim()
        if (words) edit(words.slice(0, 300))
      }
      session.onerror = (e) => {
        if (speech.current !== session) return
        report(
          e.error === 'not-allowed'
            ? '没有麦克风权限，请允许访问或改用键盘输入。'
            : e.error === 'no-speech'
              ? '没有听清，请再试一次。'
              : '语音识别暂不可用，请改用键盘输入。',
        )
      }
      session.onend = () => {
        if (speech.current !== session) return
        speech.current = null
        listen(false)
        focus()
      }
      listen(true)
      session.start()
    } catch {
      speech.current = null
      listen(false)
      report('无法启动语音识别，请检查麦克风权限。')
    }
  }
  function send() {
    if (hasText && !locked && !listening) {
      report('')
      expand('')
      submit()
      focus()
    }
  }
  const micLabel = listening ? '停止听写' : '语音输入'
  return (
    <div className="composeDock">
      <div className="dockHelp">
        <span>附件仅用于本次检索，不会入库</span>
        <span>TXT / MD · 每份 ≤ 128 KiB</span>
      </div>
      <form
        className={'questionDock' + (hasText && !listening ? ' has-text' : '')}
        aria-busy={locked}
        onSubmit={(e) => {
          e.preventDefault()
          send()
        }}
        onKeyDown={(e) => {
          if (e.key === 'Escape') {
            confirmVoice(false)
            report('')
            if (speech.current) speech.current.abort()
          }
        }}
      >
        <input
          hidden
          multiple
          type="file"
          ref={input}
          accept=".txt,.md"
          aria-label="选择本次问答附件"
          onChange={(e) => {
            const picked = Array.from(e.target.files || [])
            e.target.value = ''
            void attach(picked)
          }}
        />
        <div className="dockFiles">
          {files.map((f) => (
            <div className="dockChip" key={f.id}>
              <FileText size={16} />
              <button
                className="chipName"
                type="button"
                aria-expanded={expanded === f.id}
                data-tip={f.title}
                data-clip=""
                onClick={() => expand(expanded === f.id ? '' : f.id)}
              >
                {f.title}
              </button>
              <button
                type="button"
                className="chipRemove"
                disabled={locked}
                aria-label={'移除附件 ' + f.title}
                data-tip="移除附件"
                onClick={() => {
                  changeFiles(files.filter((x) => x.id !== f.id))
                  report('')
                  focus()
                }}
              >
                <X size={16} />
              </button>
            </div>
          ))}
        </div>
        {prompt && (
          <div className="speechPrompt">
            <span>听写使用浏览器的语音识别服务，音频可能由浏览器发送到云端处理。</span>
            <div>
              <button type="button" onClick={() => confirmVoice(false)}>
                取消
              </button>
              <button type="button" className="startMic" onClick={dictate}>
                开始听写
              </button>
            </div>
          </div>
        )}
        {error && (
          <p role="alert" className="dockError">
            {error}
          </p>
        )}
        <div
          className="dockLine"
          onClick={(e) => {
            if (e.target === e.currentTarget) focus()
          }}
        >
          <button
            type="button"
            className="dockAdd"
            data-tip="添加附件"
            aria-label="添加附件"
            disabled={locked || listening}
            onClick={() => {
              confirmVoice(false)
              input.current?.click()
            }}
          >
            <Plus size={23} />
            <span>附件</span>
          </button>
          <textarea
            aria-label="输入问题"
            ref={field}
            rows={1}
            maxLength={300}
            value={text}
            readOnly={busy || listening}
            placeholder={listening ? '正在听写…' : reading ? '正在读取附件…' : '输入问题…'}
            onPointerDown={() => focus()}
            onChange={(e) => {
              confirmVoice(false)
              report('')
              edit(e.target.value)
            }}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing && e.keyCode !== 229) {
                e.preventDefault()
                send()
              }
            }}
          />
          <div className="dockRight">
            <button
              type="button"
              className={'dockMic' + (listening ? ' recording' : '')}
              aria-label={micLabel}
              data-tip={micLabel}
              disabled={locked || (hasText && !listening)}
              aria-hidden={hasText && !listening}
              onClick={mic}
            >
              {listening ? <Square fill="currentColor" size={15} /> : <Mic size={21} />}
              <span>{listening ? '停止' : '语音'}</span>
            </button>
            <button
              type="submit"
              className="dockSend"
              data-tip="发送问题"
              aria-label="发送问题"
              disabled={!hasText || locked || listening}
              aria-hidden={!hasText || listening}
            >
              <ArrowUpRight size={22} />
              <span>发送</span>
            </button>
          </div>
        </div>
      </form>
      {tall && <div className="dockCount">{text.length} / 300</div>}
    </div>
  )
}

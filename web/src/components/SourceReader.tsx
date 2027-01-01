import { useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Crosshair, Download, FileText, FolderOpen, Minus, Plus, X } from 'lucide-react'
import { citationRange, docFrom, num, type Doc } from '../store'
import type { Citation } from '../types'

type Props = {
  doc: Doc
  close: () => void
  restore: (doc: Doc, source: string) => void
  citation?: Citation
  service: boolean
}

export default function SourceReader({ doc, close, restore, citation, service }: Props) {
  const ref = useRef<HTMLDialogElement>(null)
  const viewport = useRef<HTMLDivElement>(null)
  const highlighted = useRef<HTMLElement>(null)
  const chooser = useRef<HTMLInputElement>(null)
  const [size, resize] = useState(17)
  const [error, fail] = useState('')
  const [busy, wait] = useState(false)
  const [temporary, show] = useState<string>()
  // The built-in examples consist entirely of the supplied paragraphs, unlike user file indexes.
  const example = doc.id === doc.title && doc.chunks.length > 0
  const source = example ? doc.chunks.join('\n\n') : (doc.source ?? temporary)
  const range = useMemo(
    () =>
      source !== undefined && citation?.doc_id === doc.id
        ? citationRange(source, citation, service)
        : undefined,
    [source, citation, doc.id, service],
  )
  function locate() {
    const pane = viewport.current
    const mark = highlighted.current
    if (!pane || !mark) return
    const box = mark.getBoundingClientRect()
    const space = Math.max(18, (pane.clientHeight - box.height) / 2)
    pane.scrollTop += box.top - pane.getBoundingClientRect().top - space
  }
  useLayoutEffect(() => {
    const dialog = ref.current!
    const previous = document.activeElement
    dialog.showModal()
    return () => {
      dialog.close()
      if (previous instanceof HTMLElement && previous.isConnected) previous.focus({ preventScroll: true })
    }
  }, [])
  useLayoutEffect(() => {
    if (range) locate()
  }, [range, size])

  async function choose(file?: File) {
    if (!file || busy) return
    wait(true)
    fail('')
    try {
      if (file.name !== doc.title) throw Error('文件名不一致，请选择「' + doc.title + '」。')
      const picked = await docFrom(file, false)
      if (!ref.current?.open || picked.source === undefined) return
      if (!doc.chunks.length) {
        // A service listing alone cannot establish that a same-named file is the indexed version.
        show(picked.source)
      } else {
        if (doc.chunks.length !== picked.chunks.length || doc.chunks.some((c, i) => c !== picked.chunks[i]))
          throw Error('文件内容与入库片段不符，原资料未改动。请核对文件版本。')
        restore(doc, picked.source)
      }
    } catch (e) {
      fail(
        e instanceof TypeError
          ? '文件无法读取，请选择 UTF-8 编码的文本。'
          : e instanceof Error
            ? e.message
            : '读取失败，请重试。',
      )
    } finally {
      wait(false)
    }
  }

  function download() {
    if (source === undefined) return
    const link = document.createElement('a')
    const url = URL.createObjectURL(new Blob([source], { type: 'text/plain;charset=utf-8' }))
    link.href = url
    link.download = doc.title
    link.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }
  return (
    <dialog
      className="sourceReader"
      ref={ref}
      aria-labelledby="reader-title"
      onCancel={(e) => {
        e.preventDefault()
        close()
      }}
    >
      <div className="sourceHeading">
        <FileText size={23} />
        <h2 id="reader-title">{doc.title}</h2>
        <button aria-label="关闭全文" onClick={close}>
          <X size={21} />
        </button>
      </div>
      {source !== undefined ? (
        <>
          <div className="sourceTools">
            {range && citation ? (
              <button className="locateCitation" onClick={locate} aria-label="回到引用位置">
                <Crosshair size={16} /> 引用片段 {num(citation.chunk)}
              </button>
            ) : (
              <small>
                {example
                  ? '内置示例 · 全文'
                  : temporary !== undefined
                    ? '本次选择 · 未核对版本'
                    : /\.md$/i.test(doc.title)
                      ? 'Markdown 原文'
                      : '纯文本原文'}
              </small>
            )}
            <div className="fontTools">
              <button aria-label="减小字号" disabled={size <= 13} onClick={() => resize(size - 2)}>
                <Minus size={16} />
              </button>
              <output aria-label="字号">{size}</output>
              <button aria-label="增大字号" disabled={size >= 25} onClick={() => resize(size + 2)}>
                <Plus size={16} />
              </button>
            </div>
            {temporary === undefined && (
              <button className="sourceDownload" onClick={download}>
                <Download size={16} />
                {example ? '下载示例' : '下载原文件'}
              </button>
            )}
          </div>
          {citation && (!range || temporary !== undefined) && (
            <small className="citationNotice" role="status">
              {!range
                ? '原文与引用片段未能匹配，请核对文件版本。'
                : '当前为临时选择的文件，已匹配引用文字，文件版本未核对。'}
            </small>
          )}
          <div
            ref={viewport}
            className="sourceText"
            role="region"
            aria-label="文件全文"
            tabIndex={0}
            style={{ fontSize: size }}
          >
            {range ? (
              <>
                {source.slice(0, range.start)}
                <mark ref={highlighted}>{source.slice(range.start, range.end)}</mark>
                {source.slice(range.end)}
              </>
            ) : (
              source
            )}
          </div>
        </>
      ) : (
        <section className="sourceMissing">
          <h3>需要选择原文件</h3>
          <p>
            {doc.chunks.length
              ? '旧版只保存了检索片段。选回原文件后，系统会核对所有片段，匹配后在此浏览器保留全文。'
              : '这份资料在当前浏览器中没有原文。可选择同名文件临时阅读，系统无法核对版本，不会上传或替换资料。'}
          </p>
          <input
            hidden
            ref={chooser}
            type="file"
            accept=".md,.txt"
            aria-label="选择原文件"
            onChange={(e) => {
              choose(e.target.files?.[0])
              e.target.value = ''
            }}
          />
          <button className="sourceDownload" disabled={busy} onClick={() => chooser.current?.click()}>
            <FolderOpen size={17} />
            {busy ? '核对中…' : '选择原文件'}
          </button>
          {error && <p role="alert">{error}</p>}
        </section>
      )}
    </dialog>
  )
}

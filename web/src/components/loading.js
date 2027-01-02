;(() => {
  // An invented contour field for the title only. No survey data is drawn here.
  function drawContours(canvas) {
    const ctx = canvas.getContext('2d')
    if (!ctx) return
    const w = canvas.clientWidth,
      h = canvas.clientHeight
    if (!w || !h) return
    const ratio = Math.min(2, window.devicePixelRatio || 1, 2400 / Math.max(w, h))
    canvas.width = w * ratio
    canvas.height = h * ratio
    ctx.scale(ratio, ratio)
    const scale = Math.min(1.5, Math.max(0.64, Math.min(w / 1320, h / 790)))
    const step = 5 * scale
    const cols = Math.ceil(w / step) + 1,
      rows = Math.ceil(h / step) + 1
    const heights = new Float32Array(rows * cols)
    const hill = (x, y) => Math.exp(-x * x - y * y)
    for (let j = 0; j < rows; j++) {
      for (let i = 0; i < cols; i++) {
        const u = (i * step) / w,
          v = (j * step) / h
        const x = (i * step) / scale,
          y = (j * step) / scale
        const a = u + 0.033 * Math.sin(0.017 * y + 0.009 * x) + 0.013 * Math.sin(0.036 * y - 0.025 * x)
        const b = v + 0.04 * Math.sin(0.016 * x + 0.004 * y) + 0.016 * Math.cos(0.023 * x - 0.033 * y)
        const ridge =
          1.2 * hill((a - 0.1) / 0.24, (b - 0.22) / 0.36) +
          hill((a - 0.29) / 0.23, (b + 0.07) / 0.22) +
          1.3 * hill((a - 0.91) / 0.31, (b - 0.82) / 0.33) +
          0.58 * hill((a - 0.7) / 0.24, (b - 1.12) / 0.31) +
          0.78 * hill((a - 1.06) / 0.22, (b - 0.06) / 0.26) +
          0.62 * hill((a + 0.06) / 0.26, (b - 0.96) / 0.25)
        const detail =
          0.008 * Math.sin(0.087 * x + 0.046 * y) +
          0.007 * Math.sin(0.068 * y - 0.036 * x) +
          0.003 * Math.cos(0.123 * x - 0.16 * y)
        heights[j * cols + i] = ridge * 25 + detail * 14
      }
    }
    // Interpolate contour crossings once per size. Only the finished canvas moves.
    ctx.lineCap = 'round'
    // Keep the path bounds small for browsers that rasterize the canvas in software.
    let paths = [new Path2D(), new Path2D()]
    for (let j = 0; j < rows - 1; j++) {
      for (let i = 0; i < cols - 1; i++) {
        const k = j * cols + i
        const a = heights[k],
          b = heights[k + 1],
          c = heights[k + cols + 1],
          d = heights[k + cols]
        const max = Math.max(a, b, c, d)
        for (let z = Math.max(2, Math.ceil(Math.min(a, b, c, d))); z <= max; z++) {
          const path = paths[z % 5 === 0 ? 1 : 0]
          let next = false
          const cross = (x, y) => {
            if (next) path.lineTo((i + x) * step, (j + y) * step)
            else path.moveTo((i + x) * step, (j + y) * step)
            next = !next
          }
          if (a > z !== b > z) cross((z - a) / (b - a), 0)
          if (b > z !== c > z) cross(1, (z - b) / (c - b))
          if (c > z !== d > z) cross((z - d) / (c - d), 1)
          if (d > z !== a > z) cross(0, (z - a) / (d - a))
        }
      }
      if ((j + 1) % 8 === 0 || j === rows - 2) {
        ctx.strokeStyle = 'rgba(157,208,158,.29)'
        ctx.lineWidth = 0.8
        ctx.stroke(paths[0])
        ctx.strokeStyle = 'rgba(185,226,163,.5)'
        ctx.lineWidth = 1.15
        ctx.stroke(paths[1])
        paths = [new Path2D(), new Path2D()]
      }
    }
  }

  // This script runs before the application bundle, including in the portable file.
  const root = document.getElementById('root')
  const template = document.getElementById('loading-art')
  let pending, panel, resize
  function update() {
    if (root.getAttribute('aria-busy') !== 'true') {
      clearTimeout(pending)
      resize?.disconnect()
      panel?.remove()
      pending = panel = resize = null
      return
    }
    if (pending || panel) return
    // Debounce showing the artwork only. Finishing never waits for this timer.
    pending = setTimeout(() => {
      pending = null
      if (root.getAttribute('aria-busy') !== 'true') return
      panel = template.content.firstElementChild.cloneNode(true)
      document.body.append(panel)
      const canvas = panel.querySelector('canvas')
      resize = new ResizeObserver(() => {
        if (canvas.isConnected) drawContours(canvas)
      })
      resize.observe(canvas)
    }, 180)
  }
  new MutationObserver(update).observe(root, { attributes: true, attributeFilter: ['aria-busy'] })
  update()
})()
